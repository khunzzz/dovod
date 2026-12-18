//! Small ACIR facts for conditional division. No assumption about a hint's
//! result or a Brillig predicate: only AssertZero and explicit RANGE count.
use super::{OpcodeIndex, Worklist, signal_for};
use acir::{
    AcirField, FieldElement as F,
    circuit::{
        Circuit, Opcode,
        opcodes::{BlackBoxFuncCall, FunctionInput},
    },
    native_types::{Expression, Witness as W},
};
use std::collections::{BTreeMap, BTreeSet};

#[derive(Default)]
pub(crate) struct Facts {
    bounds: BTreeMap<W, u128>,
    bits: BTreeSet<W>,
    // Row z + x*hint = 1, backed by x*z = 0.
    zero: BTreeMap<usize, (W, W)>,
    active: BTreeMap<(W, W), u128>,
}

pub(crate) fn pair(a: W, b: W) -> (W, W) {
    if a <= b { (a, b) } else { (b, a) }
}

// Keep the integer side small: even (2^64-1)*(2^120-1)+2^120
// is far below the BN254 scalar modulus. Larger widths are not evidence.
fn small(k: F) -> Option<u64> {
    k.try_to_u64()
}

impl Facts {
    pub(crate) fn new(c: &Circuit<F>, index: &OpcodeIndex) -> Self {
        let mut facts = Self::default();
        let mut zeros = BTreeSet::new();
        for op in &c.opcodes {
            match op {
                Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                    input: FunctionInput::Witness(w),
                    num_bits: n,
                }) if *n <= 120 => {
                    let max = (1_u128 << *n) - 1;
                    facts
                        .bounds
                        .entry(*w)
                        .and_modify(|x| *x = (*x).min(max))
                        .or_insert(max);
                    if *n <= 1 {
                        facts.bits.insert(*w);
                    }
                }
                Opcode::AssertZero(e) if e.q_c.is_zero() && e.linear_combinations.is_empty() => {
                    if let [(k, x, z)] = e.mul_terms.as_slice()
                        && !k.is_zero()
                    {
                        zeros.insert(pair(*x, *z));
                    }
                }
                _ => {}
            }
        }
        for (id, op) in c.opcodes.iter().enumerate() {
            let Opcode::AssertZero(e) = op else { continue };
            if let ([(k, a, b)], [(l, z)]) =
                (e.mul_terms.as_slice(), e.linear_combinations.as_slice())
                && !l.is_zero()
                && k == l
                && e.q_c == -*l
            {
                for x in [*a, *b] {
                    if zeros.contains(&pair(x, *z)) {
                        facts.zero.insert(id, (x, *z));
                        facts.bits.insert(*z);
                        break;
                    }
                }
            }
            // s=r+b+C. When b is a bit and active, r<=max(s)-C-1.
            // Bound r independently first: otherwise s could wrap modulo p.
            if e.mul_terms.is_empty() && e.linear_combinations.len() == 3 {
                for i in 0..3 {
                    let (k, s) = e.linear_combinations[i];
                    let (j, a) = e.linear_combinations[(i + 1) % 3];
                    let (l, b) = e.linear_combinations[(i + 2) % 3];
                    if j != l || k != -j || !(j == F::one() || j == -F::one()) {
                        continue;
                    }
                    let Some(offset) = small(e.q_c * j) else {
                        continue;
                    };
                    if let Some(max) = facts
                        .bounds
                        .get(&s)
                        .and_then(|v| v.checked_sub(u128::from(offset) + 1))
                    {
                        facts
                            .active
                            .entry(pair(a, b))
                            .and_modify(|v| *v = (*v).min(max))
                            .or_insert(max);
                    }
                }
            }
        }
        let mut work = Worklist::new(index, c.opcodes.len());
        while let Some(id) = work.pop() {
            if let Opcode::AssertZero(e) = &c.opcodes[id]
                && let Some(z) = facts.bit_output(e)
                && facts.bits.insert(z)
            {
                work.notify(signal_for(z));
            }
        }
        facts
    }
    // Constants, complement, AND and AND-NOT. No inference from a name or ABI.
    fn bit_output(&self, e: &Expression<F>) -> Option<W> {
        let one = F::one();
        match (e.mul_terms.as_slice(), e.linear_combinations.as_slice()) {
            ([], [(k, z)]) if !k.is_zero() && (e.q_c.is_zero() || e.q_c == -*k) => Some(*z),
            ([], [(k, a), (l, b)]) if !k.is_zero() && k == l && e.q_c == -*k => {
                if self.bits.contains(a) {
                    Some(*b)
                } else {
                    self.bits.contains(b).then_some(*a)
                }
            }
            ([(k, a, b)], terms)
                if (*k == one || *k == -one)
                    && e.q_c.is_zero()
                    && self.bits.contains(a)
                    && self.bits.contains(b) =>
            {
                match terms {
                    [(l, z)] if *l == -*k => Some(*z),
                    [(l, x), (m, z)] if *l == -*k && m == k && (x == a || x == b) => Some(*z),
                    [(m, z), (l, x)] if *l == -*k && m == k && (x == a || x == b) => Some(*z),
                    _ => None,
                }
            }
            _ => None,
        }
    }
    pub(crate) fn zero_output(&self, id: usize, known: impl Fn(W) -> bool) -> Option<W> {
        let &(x, z) = self.zero.get(&id)?;
        (known(x) && !known(z)).then_some(z)
    }
    pub(crate) fn split(&self, q: W, k: F, r: W, unit: F, gate: Option<W>) -> bool {
        if unit != F::one() && unit != -F::one() {
            return false;
        }
        let Some(d) = small(k).or_else(|| small(-k)) else {
            return false;
        };
        let Some(&max) = self.bounds.get(&r) else {
            return false;
        };
        let limit = gate
            .and_then(|b| self.active.get(&pair(b, r)))
            .map_or(max, |v| max.min(*v));
        d >= 2 && q != r && self.bounds.contains_key(&q) && limit < u128::from(d)
    }
    /// b*(E +/- d*q +/- r)=0. At b=1 subtract two solutions, use
    /// |r-r'|<d and no wrap. At b=0 only the two products are pinned.
    pub(crate) fn gated(&self, e: &Expression<F>, known: impl Fn(W) -> bool) -> Option<(W, W, W)> {
        if !e.q_c.is_zero() || !e.linear_combinations.is_empty() || e.mul_terms.len() != 3 {
            return None;
        }
        let (_, u, v) = e.mul_terms[0];
        for b in [u, v] {
            if !self.bits.contains(&b) || !known(b) {
                continue;
            }
            let mut terms = Vec::new();
            for &(k, x, y) in &e.mul_terms {
                let w = if x == b {
                    y
                } else if y == b {
                    x
                } else {
                    break;
                };
                terms.push((k, w));
            }
            if terms.len() != 3 {
                continue;
            }
            for i in 0..3 {
                if !known(terms[i].1) {
                    continue;
                }
                let (k, q) = terms[(i + 1) % 3];
                let (l, r) = terms[(i + 2) % 3];
                if self.split(q, k, r, l, Some(b)) || self.split(r, l, q, k, Some(b)) {
                    return Some((b, q, r));
                }
            }
        }
        None
    }
}
