//! Exclude a zero pivot by testing the incident rows at one exact value.
//! A conditional range is never added to the unconditional bounds.
use super::*;

impl Plan<'_> {
    pub(super) fn excludes_cap(
        &self,
        c: &Circuit<F>,
        bounds: &division::Bounds,
        a: &Expression<F>,
    ) -> bool {
        let &[(k, q)] = a.linear_combinations.as_slice() else {
            return false;
        };
        let Some(max) = bounds.upper(q) else {
            return false;
        };
        let cap = F::from_be_bytes_reduce(&max.to_bytes_be());
        if k.is_zero() || !a.mul_terms.is_empty() || !(k * cap + a.q_c).is_zero() {
            return false;
        }
        for &id in self.index.sites(signal_for(q)) {
            let Some(left) = self.cap_work.get().checked_sub(1) else {
                break;
            };
            self.cap_work.set(left);
            let Opcode::AssertZero(e) = &c.opcodes[id] else {
                continue;
            };
            let cost = e.linear_combinations.len() + 2 * e.mul_terms.len();
            let Some(left) = left.checked_sub(cost) else {
                break;
            };
            self.cap_work.set(left);
            if outside(e, q, cap, bounds) == Some(true)
                || self
                    .images
                    .get_or_init(|| image::Images::build(c, bounds, self.index))
                    .impossible_at_cap(e, q, cap, bounds)
            {
                return true;
            }
        }
        false
    }
}

// After substitution, enclose the sum as an integer interval
// [constant-negative, constant+positive]. Every product of canonical
// representatives is nonnegative, including squares and repeated terms.
fn outside(e: &Expression<F>, q: Witness, cap: F, bounds: &division::Bounds) -> Option<bool> {
    let p = field_modulus();
    let mut constant = e.q_c;
    let mut negative = BigUint::zero();
    let mut positive = BigUint::zero();
    let linear = e.linear_combinations.iter().map(|&(k, x)| (k, x, None));
    let products = e.mul_terms.iter().map(|&(k, x, y)| (k, x, Some(y)));
    for (mut k, x, y) in linear.chain(products) {
        let mut extent = BigUint::one();
        let mut fixed = true;
        for w in [Some(x), y].into_iter().flatten() {
            if w == q {
                k = k * cap;
            } else {
                fixed = false;
                extent *= bounds.upper_at_cap(q, w)?;
            }
        }
        if fixed {
            constant += k;
        } else {
            let pos = to_biguint(k);
            let neg = &p - &pos;
            if neg < pos {
                negative += neg * extent;
            } else {
                positive += pos * extent;
            }
        }
    }
    let center = to_biguint(constant);
    Some(negative < center && center + positive < p)
}
