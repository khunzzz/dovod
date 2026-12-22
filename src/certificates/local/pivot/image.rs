//! Evaluate small arithmetic definitions over every assignment of their
//! Boolean leaves. Reachable values are a subset of the table, since we
//! may have ignored other constraints. Reason over all remaining assignments.
use super::{
    AcirField, BTreeMap, Circuit, Expression, F, Known, Opcode, OpcodeIndex, Row, Witness,
    Worklist, division::Bounds, signal_for,
};
use num_traits::One;
use std::cell::Cell;

const MAX_BITS: usize = 8;
const WORK: usize = 200_000;

struct Table {
    bits: Vec<Witness>,
    values: Vec<F>,
}

impl Table {
    fn at(&self, bits: &[Witness], mask: usize) -> F {
        let mut i = 0;
        for (j, b) in self.bits.iter().enumerate() {
            let pos = bits.binary_search(b).expect("operand belongs to union");
            i |= ((mask >> pos) & 1) << j;
        }
        self.values[i]
    }
}

#[derive(Default)]
pub(super) struct Images {
    tables: BTreeMap<Witness, Table>,
    joint_work: Cell<usize>,
    cap_work: Cell<usize>,
    ratio_work: Cell<usize>,
}

fn operands(e: &Expression<F>) -> impl Iterator<Item = Witness> + '_ {
    e.linear_combinations
        .iter()
        .map(|t| t.1)
        .chain(e.mul_terms.iter().flat_map(|&(_, a, b)| [a, b]))
}

fn size(e: &Expression<F>) -> usize {
    1 + e.linear_combinations.len() + 2 * e.mul_terms.len()
}

impl Images {
    pub(super) fn build(c: &Circuit<F>, bounds: &Bounds, index: &OpcodeIndex) -> Self {
        let mut tables = Self::default();
        if c.opcodes.len() > super::super::IMAGE_OPS {
            return tables;
        }
        let mut left = WORK;
        let mut work = Worklist::new(index, c.opcodes.len());
        while let Some(id) = work.pop() {
            let Opcode::AssertZero(e) = &c.opcodes[id] else {
                continue;
            };
            if left < size(e) {
                break;
            }
            left -= size(e);
            for v in operands(e) {
                if bounds.upper(v).is_some_and(One::is_one) {
                    tables.tables.entry(v).or_insert_with(|| Table {
                        bits: vec![v],
                        values: vec![F::zero(), F::one()],
                    });
                }
            }
            if let Some((w, t)) = tables.definition(e, &mut left) {
                tables.tables.insert(w, t);
                work.notify(signal_for(w));
            }
        }
        tables.joint_work.set(WORK);
        tables.cap_work.set(WORK);
        tables.ratio_work.set(WORK);
        tables
    }

    fn definition(&self, e: &Expression<F>, left: &mut usize) -> Option<(Witness, Table)> {
        let mut output = None;
        for &(k, w) in &e.linear_combinations {
            if !self.tables.contains_key(&w) {
                // Refuse repeated occurrences, even if they might cancel.
                if k.is_zero() || output.is_some() {
                    return None;
                }
                output = Some((k, w));
            }
        }
        let (k, w) = output?;
        if e.mul_terms.iter().any(|&(_, x, y)| x == w || y == w) {
            return None;
        }
        let bits = self.union(operands(e).filter(|v| *v != w))?;
        let count = 1 << bits.len();
        *left = left.checked_sub(count * size(e))?;
        let scale = -k.inverse();
        let values = (0..count)
            .map(|mask| self.eval(e, &bits, mask, Some(w)) * scale)
            .collect();
        Some((w, Table { bits, values }))
    }

    fn union(&self, inputs: impl Iterator<Item = Witness>) -> Option<Vec<Witness>> {
        let mut bits = vec![];
        for v in inputs {
            for b in &self.tables.get(&v)?.bits {
                if let Err(pos) = bits.binary_search(b) {
                    if bits.len() == MAX_BITS {
                        return None;
                    }
                    bits.insert(pos, *b);
                }
            }
        }
        Some(bits)
    }

    fn eval(&self, e: &Expression<F>, bits: &[Witness], mask: usize, omit: Option<Witness>) -> F {
        let get = |v| self.tables[&v].at(bits, mask);
        let mut sum = e.q_c;
        for &(a, v) in &e.linear_combinations {
            if Some(v) != omit {
                sum += a * get(v);
            }
        }
        for &(a, x, y) in &e.mul_terms {
            sum += a * get(x) * get(y);
        }
        sum
    }

    // At a zero of A the original equation also requires B=0. If B
    // cannot be tabulated we can still exclude every zero of A alone.
    pub(super) fn excludes(&self, a: &Expression<F>, b: Option<&Expression<F>>) -> bool {
        if let &[(k, x)] = a.linear_combinations.as_slice()
            && !k.is_zero()
            && self
                .tables
                .get(&x)
                .is_some_and(|t| !t.values.contains(&(-a.q_c * k.inverse())))
        {
            return true;
        }
        let joint = b.and_then(|b| self.union(operands(a).chain(operands(b))));
        let (bits, remainder) = match joint {
            Some(bits) => (bits, b),
            None => {
                let Some(bits) = self.union(operands(a)) else {
                    return false;
                };
                (bits, None)
            }
        };
        let count = 1 << bits.len();
        let cost = count * (size(a) + remainder.map_or(0, size));
        let Some(left) = self.joint_work.get().checked_sub(cost) else {
            return false;
        };
        self.joint_work.set(left);
        (0..count).all(|mask| {
            !self.eval(a, &bits, mask, None).is_zero()
                || remainder.is_some_and(|r| !self.eval(r, &bits, mask, None).is_zero())
        })
    }

    // At q=cap, substitute all available definitions on the SAME bit
    // assignment. A missing definition stays symbolic. All assignments
    // must leave an impossible affine row, even the last one.
    pub(super) fn impossible_at_cap(
        &self,
        e: &Expression<F>,
        q: Witness,
        cap: F,
        bounds: &Bounds,
    ) -> bool {
        let mut inputs = operands(e)
            .filter(|v| *v != q && self.tables.contains_key(v))
            .peekable();
        if inputs.peek().is_none() {
            return false;
        }
        let Some(bits) = self.union(inputs) else {
            return false;
        };
        let count = 1 << bits.len();
        let Some(left) = self.cap_work.get().checked_sub(count * size(e)) else {
            return false;
        };
        self.cap_work.set(left);
        (0..count).all(|mask| {
            Row::reduce(e, |w| {
                if w == q {
                    Some(cap)
                } else {
                    self.tables.get(&w).map(|t| t.at(&bits, mask))
                }
            })
            .is_some_and(|r| r.impossible_with(|w| bounds.upper_at_cap(q, w), true))
        })
    }

    // An impossible value of a Boolean witness forces the other value.
    // Recheck the original row, even if a previous ratio used the same bit.
    pub(super) fn forced_bit(&self, e: &Expression<F>, w: Witness, bounds: &Bounds) -> bool {
        if !bounds.upper(w).is_some_and(One::is_one) {
            return false;
        }
        let Some(left) = self.ratio_work.get().checked_sub(2 * size(e)) else {
            return false;
        };
        self.ratio_work.set(left);
        [F::zero(), F::one()].into_iter().any(|bit| {
            Row::reduce(e, |v| (v == w).then_some(bit)).is_some_and(|r| r.impossible(bounds, true))
        })
    }

    // For each assignment the equation reduces to k*h + R(shared) = 0.
    // The free bits can differ between copies. Compare the entire affine
    // quotient to one representative per assignment of the shared bits.
    pub(super) fn ratio(
        &self,
        e: &Expression<F>,
        known: &Known,
        bounds: &Bounds,
    ) -> Option<Witness> {
        let mut unknown =
            operands(e).filter(|w| !known.wires.contains(w) && !self.tables.contains_key(w));
        let h = unknown.next()?;
        if unknown.any(|w| w != h) {
            return None;
        }
        let bits = self.union(operands(e).filter(|w| self.tables.contains_key(w)))?;
        if bits.is_empty() {
            return None;
        }
        let count = 1usize << bits.len();
        self.ratio_work
            .set(self.ratio_work.get().checked_sub(count * size(e))?);
        let mut shared = 0;
        for (i, w) in bits.iter().enumerate() {
            if known.wires.contains(w) {
                shared |= 1usize << i;
            }
        }
        let mut first = BTreeMap::new();
        for mask in 0..count {
            let mut r = Row::reduce(e, |w| self.tables.get(&w).map(|t| t.at(&bits, mask)))?;
            let Some(k) = r.terms.remove(&h) else {
                // If R has a root in the input box, this row cannot fix h.
                // Skip only assignments whose entire box excludes zero.
                if r.impossible(bounds, true) {
                    continue;
                }
                return None;
            };
            if let Some((l, s)) = first.get(&(mask & shared)) {
                if !same_ratio(k, &r, *l, s) {
                    return None;
                }
            } else {
                first.insert(mask & shared, (k, r));
            }
        }
        (!first.is_empty()).then_some(h)
    }
}

// Row::reduce has combined repeated terms and removed all zero coefficients.
fn same_ratio(k: F, r: &Row, l: F, s: &Row) -> bool {
    r.constant * l == s.constant * k
        && r.terms.len() == s.terms.len()
        && r.terms
            .iter()
            .all(|(w, a)| s.terms.get(w).is_some_and(|b| *a * l == *b * k))
}
