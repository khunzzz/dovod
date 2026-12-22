//! Given one undetermined h in A*h+B=0 and identical A,B in both copies,
//! exclude the A=0 branch or prove h is fixed within it. Branch assignments
//! stay local. The only conclusion about the two copies is equality of h.
use super::{
    AcirField, BTreeMap, Circuit, F, Known, Opcode, OpcodeIndex, Witness, Worklist, division,
    signal_for,
};
use crate::field::{field_modulus, to_biguint};
use acir::native_types::Expression;
use num_bigint::BigUint;
use num_traits::{One, Zero};
use std::cell::{Cell, OnceCell};

mod affine;
mod canonical;
mod cap;
mod image;
pub(super) const PREFIX_BUDGET: usize = 2_000_000;

type Values = BTreeMap<Witness, F>;
pub(super) const BUDGET: usize = 200_000;
const PER_BRANCH: usize = 256;

pub(super) struct Plan<'a> {
    index: &'a OpcodeIndex,
    pub(super) nonzero: BTreeMap<Witness, usize>,
    constants: OnceCell<Values>,
    bounded_constants: OnceCell<Values>,
    affine_values: OnceCell<affine::Domains>,
    images: OnceCell<image::Images>,
    cap_work: Cell<usize>,
}

// This is an equation in ONE copy, not the difference of two equations.
// A known wire need not be a constant. Only substitute actual field values
// established by the equations in the current branch.
#[derive(Default)]
struct Row {
    terms: Values,
    constant: F,
}

enum Finding {
    Empty,
    Forced(Witness, F),
    Open,
}

impl Row {
    fn add(&mut self, w: Witness, k: F, value: &impl Fn(Witness) -> Option<F>) {
        if let Some(v) = value(w) {
            self.constant += k * v;
        } else {
            *self.terms.entry(w).or_default() += k;
        }
    }

    fn reduce(e: &Expression<F>, value: impl Fn(Witness) -> Option<F>) -> Option<Self> {
        let mut row = Self {
            constant: e.q_c,
            ..Default::default()
        };
        for &(k, w) in &e.linear_combinations {
            row.add(w, k, &value);
        }
        for &(k, a, b) in &e.mul_terms {
            if k.is_zero() {
                continue;
            }
            if let Some(v) = value(a) {
                row.add(b, k * v, &value);
            } else if let Some(v) = value(b) {
                row.add(a, k * v, &value);
            } else {
                return None;
            }
        }
        row.terms.retain(|_, k| !k.is_zero());
        Some(row)
    }

    fn singleton(&self) -> Option<(Witness, F)> {
        if self.terms.len() != 1 {
            return None;
        }
        let (&w, &k) = self.terms.first_key_value()?;
        Some((w, -self.constant * k.inverse()))
    }

    fn forced(&self, bounds: Option<&division::Bounds>) -> Option<(Witness, F)> {
        if self.terms.len() != 2 {
            return self.singleton();
        }
        let bounds = bounds?;
        match self.classify(|w| bounds.upper(w), true) {
            Finding::Forced(w, v) => Some((w, v)),
            _ => None,
        }
    }

    // Write each negative term -a*x as a*(max-x)-a*max, then every
    // possible integer sum lies in [0,width] and is divisible by gcd.
    // The residue alone is insufficient if another lift fits the interval.
    fn impossible(&self, bounds: &division::Bounds, gaps: bool) -> bool {
        self.impossible_with(|w| bounds.upper(w), gaps)
    }

    fn impossible_with<'a>(
        &self,
        upper: impl Fn(Witness) -> Option<&'a BigUint>,
        gaps: bool,
    ) -> bool {
        matches!(self.classify(upper, gaps), Finding::Empty)
    }

    fn classify<'a>(&self, upper: impl Fn(Witness) -> Option<&'a BigUint>, gaps: bool) -> Finding {
        if self.terms.is_empty() {
            return if self.constant.is_zero() {
                Finding::Open
            } else {
                Finding::Empty
            };
        }
        if let Some((w, value)) = self.singleton() {
            return if upper(w).is_some_and(|max| to_biguint(value) > *max) {
                Finding::Empty
            } else {
                Finding::Forced(w, value)
            };
        }
        let p = field_modulus();
        let mut target = to_biguint(-self.constant);
        let mut width = BigUint::zero();
        let mut gcd = BigUint::zero();
        for (&w, &k) in &self.terms {
            let Some(max) = upper(w) else {
                return Finding::Open;
            };
            let pos = to_biguint(k);
            let neg = &p - &pos;
            let negative = neg < pos;
            let mut a = if negative { neg } else { pos };
            let extent = &a * max;
            if negative {
                target += &extent;
            }
            width += extent;
            while !a.is_zero() {
                let r = &gcd % &a;
                gcd = a;
                a = r;
            }
        }
        target %= &p;
        // A feasible sum equals gcd*t with t >= 0. Since 0 < gcd < p,
        // the smallest such integer in the residue class is obtained by
        // dividing in F first. This tests ALL lifts, even across many wraps.
        if target > width {
            return Finding::Empty;
        }
        let first = if (&target % &gcd).is_zero() {
            target
        } else {
            let g = F::from_be_bytes_reduce(&gcd.to_bytes_be());
            let r = F::from_be_bytes_reduce(&target.to_bytes_be());
            to_biguint(r * g.inverse()) * &gcd
        };
        if first > width {
            return Finding::Empty;
        }
        // Only use a single integer equation if no later lift can fit.
        if !gaps || self.terms.len() != 2 || &first + &p * &gcd <= width {
            return Finding::Open;
        }
        let mut terms = self.terms.iter().map(|(&w, &k)| {
            let a = to_biguint(k);
            let b = &p - &a;
            (w, b < a, a.min(b) / &gcd, upper(w).unwrap())
        });
        let (w, complemented, a, x) = terms.next().unwrap();
        let (_, _, b, y) = terms.next().unwrap();
        let t = first / gcd;
        // After dividing by gcd, x lies in one residue class modulo b.
        // A second point at distance b must be excluded before substitution.
        let span = &b * y;
        let low = if t > span {
            (&t - span + &a - BigUint::one()) / &a
        } else {
            BigUint::zero()
        };
        let high = (&t / &a).min(x.clone());
        if low > high {
            return Finding::Empty;
        }
        let first = if b.is_one() {
            low
        } else {
            let Some(inv) = a.modinv(&b) else {
                return Finding::Open;
            };
            let offset = ((t * inv) % &b + &b - (&low % &b)) % &b;
            low + offset
        };
        if first > high {
            return Finding::Empty;
        }
        if &first + &b <= high {
            return Finding::Open;
        }
        // Only this coordinate is needed. Revisiting the same equation
        // after substitution recovers the other coordinate as a singleton.
        let value = if complemented { x - first } else { first };
        Finding::Forced(w, F::from_be_bytes_reduce(&value.to_bytes_be()))
    }
}

// Split without presuming that a single value of A has already been found.
// Every variable besides h must be identical across the two solutions.
fn split(e: &Expression<F>, known: &Known) -> Option<(Witness, Expression<F>, Expression<F>)> {
    let unknown = |w: &Witness| !known.wires.contains(w);
    let h = e
        .mul_terms
        .iter()
        .flat_map(|&(_, a, b)| [a, b])
        .find(unknown)?;
    let mut a = Expression::default();
    let mut b = Expression {
        q_c: e.q_c,
        ..Default::default()
    };
    for &(k, x, y) in &e.mul_terms {
        if x == h || y == h {
            let w = if x == h { y } else { x };
            if unknown(&w) {
                return None;
            }
            a.linear_combinations.push((k, w));
        } else if unknown(&x) || unknown(&y) {
            return None;
        } else {
            b.mul_terms.push((k, x, y));
        }
    }
    for &(k, w) in &e.linear_combinations {
        if w == h {
            a.q_c += k;
        } else if unknown(&w) {
            return None;
        } else {
            b.linear_combinations.push((k, w));
        }
    }
    Some((h, a, b))
}

impl<'a> Plan<'a> {
    pub(super) fn new(index: &'a OpcodeIndex, nonzero: BTreeMap<Witness, usize>) -> Self {
        Self {
            index,
            nonzero,
            constants: OnceCell::new(),
            bounded_constants: OnceCell::new(),
            affine_values: OnceCell::new(),
            images: OnceCell::new(),
            cap_work: Cell::new(BUDGET),
        }
    }

    fn constants(&self, c: &Circuit<F>) -> &Values {
        self.collect_constants(c, None)
    }

    // Both caches are unconditional. Never seed either with values from
    // a hypothetical zero pivot. Legacy pivot replay only uses singletons.
    fn collect_constants(&self, c: &Circuit<F>, bounds: Option<&division::Bounds>) -> &Values {
        let cache = if bounds.is_some() {
            &self.bounded_constants
        } else {
            &self.constants
        };
        cache.get_or_init(|| {
            let mut out = Values::new();
            let mut work = Worklist::new(self.index, c.opcodes.len());
            for _ in 0..BUDGET {
                let Some(i) = work.pop() else {
                    break;
                };
                if let Opcode::AssertZero(e) = &c.opcodes[i]
                    && let Some(row) = Row::reduce(e, |w| out.get(&w).copied())
                    && let Some((w, v)) = row.forced(bounds)
                {
                    out.insert(w, v);
                    work.notify(signal_for(w));
                }
            }
            out
        })
    }

    pub(super) fn finite(
        &self,
        c: &Circuit<F>,
        bounds: &division::Bounds,
        id: usize,
        known: &Known,
    ) -> Option<Witness> {
        let Opcode::AssertZero(e) = &c.opcodes[id] else {
            return None;
        };
        let &(_, x, y) = e.mul_terms.first()?;
        if c.opcodes.len() > super::IMAGE_OPS {
            return None;
        }
        let images = || {
            self.images
                .get_or_init(|| image::Images::build(c, bounds, self.index))
        };
        if let Some((h, a, b)) = split(e, known) {
            return (self.excludes_cap(c, bounds, &a)
                || images().excludes(&a, Some(&b))
                || images().forced_bit(e, h, bounds))
            .then_some(h);
        }
        if let Some(h) = images().ratio(e, known, bounds) {
            return Some(h);
        }
        // Even when the multiplier differs across solutions, an exact
        // product A*h=0 with A never zero determines h=0 in each copy.
        if !e.q_c.is_zero() {
            return None;
        }
        for h in [x, y] {
            if known.wires.contains(&h)
                || e.linear_combinations.iter().any(|&(_, w)| w != h)
                || e.mul_terms.iter().any(|&(_, u, v)| (u == h) == (v == h))
            {
                continue;
            }
            let mut a = Expression::default();
            for &(k, _) in &e.linear_combinations {
                a.q_c += k;
            }
            for &(k, u, v) in &e.mul_terms {
                a.linear_combinations.push((k, if u == h { v } else { u }));
            }
            if images().excludes(&a, None) {
                return Some(h);
            }
        }
        None
    }

    pub(super) fn prove(
        &self,
        c: &Circuit<F>,
        bounds: &division::Bounds,
        id: usize,
        known: &Known,
        fuel: &mut usize,
        gaps: bool,
    ) -> Option<Witness> {
        if *fuel == 0 {
            return None;
        }
        let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
            return None;
        };
        if gaps && let Some(h) = self.finite(c, bounds, id, known) {
            *fuel -= 1;
            return Some(h);
        }
        let (h, a, b) = split(e, known)?;
        // split established that A and B agree in both copies. For A=k*x,
        // a separate nonzero constant product containing x refutes A=0
        // directly, even if propagating B=0 would exhaust the branch budget.
        if a.q_c.is_zero()
            && let &[(k, x)] = a.linear_combinations.as_slice()
            && !k.is_zero()
            && self.nonzero.contains_key(&x)
        {
            *fuel -= 1;
            return Some(h);
        }
        let base = self.collect_constants(c, gaps.then_some(bounds));
        let mut local = Values::new();
        let mut wake = Vec::new();
        let mut left = PER_BRANCH.min(*fuel);
        // Enforce A=B=0, then propagate each forced value to its incident
        // equations. No branch state is shared between calls or replays.
        let mut visit = |expr: Option<&Expression<F>>, wake: &mut Vec<Witness>| -> Option<bool> {
            left = left.checked_sub(1)?;
            *fuel -= 1;
            let Some(e) = expr else {
                return Some(false);
            };
            let Some(row) = Row::reduce(e, |w| local.get(&w).or_else(|| base.get(&w)).copied())
            else {
                return Some(false);
            };
            match row.classify(|w| bounds.upper(w), gaps) {
                Finding::Empty => Some(true),
                Finding::Open => Some(false),
                // Both copies must satisfy A=B=0 if h differs. Every value
                // in this branch is forced by that same premise, so a fixed
                // h also rules out a difference, even on a feasible branch.
                Finding::Forced(w, _) if gaps && w == h => Some(true),
                Finding::Forced(w, v) => {
                    local.insert(w, v);
                    wake.push(w);
                    Some(false)
                }
            }
        };
        if visit(Some(&a), &mut wake)? || visit(Some(&b), &mut wake)? {
            return Some(h);
        }
        while let Some(w) = wake.pop() {
            for &i in self.index.sites(signal_for(w)) {
                // Charge even ignored sites: a single witness can have
                // arbitrarily many users outside arithmetic rows.
                let expr = match &c.opcodes[i] {
                    Opcode::AssertZero(row) => Some(row),
                    _ => None,
                };
                if visit(expr, &mut wake)? {
                    return Some(h);
                }
            }
        }
        if gaps
            && c.opcodes.len() <= super::IMAGE_OPS
            && let &[(k, w)] = a.linear_combinations.as_slice()
            && !k.is_zero()
            && self
                .affine_values
                .get_or_init(|| affine::derive(c, bounds, self.index, base, BUDGET))
                .get(&w)
                .is_some_and(|values| !values.contains(&(-a.q_c * k.inverse())))
        {
            return Some(h);
        }
        None
    }
}
