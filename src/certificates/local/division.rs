//! Integer uniqueness for q*d+r in the canonical field interval.
//! All premises come from ACIR; no value computed by Brillig is assumed.
use super::{BTreeMap, BTreeSet, BlackBoxFuncCall, Circuit, F, FunctionInput, Opcode, Witness};
use crate::field::{field_modulus, to_biguint};
use acir::AcirField;
use num_bigint::BigUint;
use num_traits::One;

#[derive(Default)]
pub(super) struct Bounds {
    max: BTreeMap<Witness, BigUint>,
    // At q=max(q), z must equal 1. Then gated[(z, r)] bounds r.
    edge: BTreeMap<Witness, BTreeSet<Witness>>,
    gated: BTreeMap<(Witness, Witness), BigUint>,
}

impl Bounds {
    pub(super) fn is_empty(&self) -> bool {
        self.max.is_empty()
    }

    pub(super) fn new(c: &Circuit<F>) -> Self {
        let mut b = Self::default();
        for op in &c.opcodes {
            let Opcode::BlackBoxFuncCall(call) = op else {
                continue;
            };
            match *call {
                BlackBoxFuncCall::RANGE {
                    input: FunctionInput::Witness(w),
                    num_bits,
                } if num_bits < F::max_num_bits() => {
                    b.tighten(w, (BigUint::one() << num_bits) - BigUint::one());
                }
                // ACVM checks both operand widths. The ACIR translation and
                // check_bitwise enforce those same bounds, even if Noir
                // removes a redundant RANGE on the result of a cast.
                BlackBoxFuncCall::AND {
                    lhs,
                    rhs,
                    output,
                    num_bits,
                }
                | BlackBoxFuncCall::XOR {
                    lhs,
                    rhs,
                    output,
                    num_bits,
                } if (1..F::max_num_bits()).contains(&num_bits) => {
                    let max = (BigUint::one() << num_bits) - BigUint::one();
                    for arg in [lhs, rhs, FunctionInput::Witness(output)] {
                        if let FunctionInput::Witness(w) = arg {
                            b.tighten(w, max.clone());
                        }
                    }
                }
                _ => {}
            }
        }
        b.derive(c)
    }

    // Only bounds already proved unconditionally enter the branch.
    // Re-derive shifts after substituting its shared selector, without
    // allowing the resulting narrower bounds to escape that branch.
    pub(super) fn restricted(&self, c: &Circuit<F>) -> Self {
        let mut b = Self::default();
        for op in &c.opcodes {
            let Opcode::AssertZero(e) = op else { continue };
            for w in e
                .linear_combinations
                .iter()
                .map(|t| t.1)
                .chain(e.mul_terms.iter().flat_map(|t| [t.1, t.2]))
            {
                if let Some(n) = self.upper(w) {
                    b.max.entry(w).or_insert_with(|| n.clone());
                }
            }
        }
        b.derive(c)
    }

    fn derive(mut self, c: &Circuit<F>) -> Self {
        let b = &mut self;
        if b.max.is_empty() {
            return self;
        }
        let p = field_modulus();
        for op in &c.opcodes {
            let Opcode::AssertZero(e) = op else { continue };
            if e.mul_terms.is_empty()
                && let &[(k, x), (l, y)] = e.linear_combinations.as_slice()
                && (k == F::one() || k == -F::one())
            {
                if k == l {
                    // x+y=C as integers only if the upper bounds exclude wrap.
                    let limit = to_biguint(-k * e.q_c);
                    if let (Some(a), Some(d)) = (b.max.get(&x), b.max.get(&y))
                        && a + d < p
                    {
                        b.tighten(x, limit.clone());
                        b.tighten(y, limit);
                    }
                } else if k == -l {
                    // Check each direction separately as an integer shift.
                    b.shift(x, y, to_biguint(k * e.q_c), &p);
                    b.shift(y, x, to_biguint(l * e.q_c), &p);
                }
            }
            if e.q_c.is_zero()
                && e.linear_combinations.is_empty()
                && let &[(k, x, y)] = e.mul_terms.as_slice()
                && !k.is_zero()
            {
                b.gated.insert((x, y), BigUint::default());
                b.gated.insert((y, x), BigUint::default());
            }
        }
        for op in &c.opcodes {
            let Opcode::AssertZero(e) = op else { continue };
            let &[(k, x, y)] = e.mul_terms.as_slice() else {
                continue;
            };
            let &[a, d] = e.linear_combinations.as_slice() else {
                continue;
            };
            if k.is_zero() {
                continue;
            }
            if e.q_c.is_zero() {
                // t = z*(r+C). Only at z=1 can RANGE(t) bound r.
                if k == F::one() || k == -F::one() {
                    for ((j, t), (l, z)) in [(a, d), (d, a)] {
                        if j != -k || (z != x && z != y) {
                            continue;
                        }
                        let r = if x == z { y } else { x };
                        let offset = to_biguint(l * k);
                        if let (Some(rmax), Some(tmax)) = (b.max.get(&r), b.max.get(&t))
                            && rmax + &offset < p
                            && tmax >= &offset
                        {
                            let limit = tmax - offset;
                            let entry = b.gated.entry((z, r)).or_insert_with(|| limit.clone());
                            if *entry > limit {
                                *entry = limit;
                            }
                        }
                    }
                }
                continue;
            }
            for (q, h) in [(x, y), (y, x)] {
                let Some(max) = b.max.get(&q) else { continue };
                let cap = F::from_be_bytes_reduce(&max.to_bytes_be());
                // k*(q-cap)*h + constant*(1-z) = 0. No inverse needed.
                for ((j, w), (l, z)) in [(a, d), (d, a)] {
                    if w == h && j == -k * cap && l == -e.q_c {
                        b.edge.entry(q).or_default().insert(z);
                    }
                }
            }
        }
        self
    }

    pub(super) fn upper(&self, w: Witness) -> Option<&BigUint> {
        self.max.get(&w)
    }

    // Valid only in the branch q = upper(q). Each edge indicator is
    // then one, so the corresponding gated bounds may be intersected.
    pub(super) fn upper_at_cap(&self, q: Witness, w: Witness) -> Option<&BigUint> {
        let ordinary = self.upper(w);
        self.edge
            .get(&q)
            .into_iter()
            .flatten()
            .take(64)
            .filter_map(|&z| self.gated.get(&(z, w)))
            .chain(ordinary)
            .min()
    }

    fn tighten(&mut self, w: Witness, limit: BigUint) {
        if self.max.get(&w).is_none_or(|old| &limit < old) {
            self.max.insert(w, limit);
        }
    }

    fn shift(&mut self, x: Witness, y: Witness, offset: BigUint, p: &BigUint) {
        if let (Some(a), Some(b)) = (self.max.get(&x), self.max.get(&y))
            && a + &offset < *p
            && b >= &offset
        {
            self.tighten(x, b - offset);
        }
    }

    pub(super) fn proves(&self, x: (Witness, F), y: (Witness, F)) -> bool {
        self.split(x, y) || self.split(y, x)
    }

    fn split(&self, (q, k): (Witness, F), (r, l): (Witness, F)) -> bool {
        if l != F::one() && l != -F::one() {
            return false;
        }
        let (Some(qmax), Some(rmax)) = (self.max.get(&q), self.max.get(&r)) else {
            return false;
        };
        // k/l must be a positive integer d. The same field residue is used
        // in both copies, and the bounds below justify its integer meaning.
        let d = to_biguint(k * l);
        if d <= *rmax || d <= BigUint::one() {
            return false;
        }
        let top = &d * qmax;
        let p = field_modulus();
        if top >= p {
            return false;
        }
        // Below qmax, d*q+r < d*qmax. On the last row use either the
        // ordinary no-wrap bound or the conditional upper bound on r.
        &top + rmax < p
            || self
                .upper_at_cap(q, r)
                .is_some_and(|bound| &top + bound < p)
    }
}
