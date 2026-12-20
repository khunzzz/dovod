//! A field equality of two full-width positional expansions is insufficient
//! by itself. Prove an integer upper bound in a single ACIR solution by
//! excluding every first digit larger than the corresponding digit of p-1.
use super::*;
use num_traits::ToPrimitive;

struct Branch<'a> {
    c: &'a Circuit<F>,
    bounds: &'a division::Bounds,
    index: &'a OpcodeIndex,
    skip: usize,
    values: Values,
    trail: Vec<Witness>,
}

impl Branch<'_> {
    fn rollback(&mut self, mark: usize) {
        for w in self.trail.drain(mark..) {
            self.values.remove(&w);
        }
    }

    // Only forced field constants enter the trail. Equal-across-solutions
    // wires may take different values at different inputs, so never use
    // Known here. None means inconclusive, including exhaustion of fuel.
    fn contradicts(&mut self, w: Witness, v: F, fuel: &mut usize) -> Option<bool> {
        *fuel = fuel.checked_sub(1)?;
        if let Some(old) = self.values.get(&w) {
            return Some(*old != v);
        }
        let mut cursor = self.trail.len();
        self.values.insert(w, v);
        self.trail.push(w);
        while cursor < self.trail.len() {
            let w = self.trail[cursor];
            cursor += 1;
            for &id in self.index.sites(signal_for(w)) {
                *fuel = fuel.checked_sub(1)?;
                if id == self.skip {
                    continue;
                }
                let Opcode::AssertZero(e) = &self.c.opcodes[id] else {
                    continue;
                };
                *fuel = fuel.checked_sub(e.linear_combinations.len() + e.mul_terms.len())?;
                let Some(row) = Row::reduce(e, |x| self.values.get(&x).copied()) else {
                    continue;
                };
                if let Some((x, value)) = row.singleton() {
                    if self
                        .bounds
                        .upper(x)
                        .is_some_and(|max| to_biguint(value) > *max)
                    {
                        return Some(true);
                    }
                    self.values.insert(x, value);
                    self.trail.push(x);
                } else if row.impossible(self.bounds, true) {
                    return Some(true);
                }
            }
        }
        Some(false)
    }
}

impl Plan<'_> {
    pub(in crate::certificates::local) fn canonical(
        &self,
        c: &Circuit<F>,
        bounds: &division::Bounds,
        id: usize,
        known: &Known,
        fuel: &mut usize,
    ) -> Option<Vec<Witness>> {
        let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
            return None;
        };
        if e.linear_combinations.len() < 32 || *fuel == 0 {
            return None;
        }
        let row = super::super::residual(c, id, known)?;
        let bits = match row.len() {
            254 => 1,
            32 => 8,
            _ => return None,
        };
        let radix = 1u32 << bits;
        let max = BigUint::from(radix - 1);
        let mut ordered = BTreeMap::new();
        for &(w, k) in &row {
            if bounds.upper(w)? > &max || ordered.insert(to_biguint(k), w).is_some() {
                return None;
            }
        }
        // Match field coefficients, including high powers whose shortest
        // signed representative could have the opposite sign.
        let mut weight = if ordered.contains_key(&BigUint::one()) {
            F::one()
        } else {
            -F::one()
        };
        let mut cap = field_modulus() - BigUint::one();
        let mut digits = vec![];
        for _ in 0..row.len() {
            let w = ordered.remove(&to_biguint(weight))?;
            digits.push((w, (&cap & &max).to_u32()?));
            cap >>= bits;
            weight = weight * F::from(radix);
        }
        if !cap.is_zero() {
            return None;
        }
        let mut branch = Branch {
            c,
            bounds,
            index: self.index,
            skip: id,
            values: Values::new(),
            trail: vec![],
        };
        for &(w, limit) in digits.iter().rev() {
            let mark = branch.trail.len();
            let upper = bounds.upper(w)?.to_u32()?;
            for d in limit + 1..=upper {
                if !branch.contradicts(w, F::from(d), fuel)? {
                    return None;
                }
                branch.rollback(mark);
            }
            // If equality is impossible, every remaining extension is
            // already smaller. Otherwise keep its consequences for reuse.
            if limit > upper || branch.contradicts(w, F::from(limit), fuel)? {
                break;
            }
        }
        Some(digits.into_iter().map(|(w, _)| w).collect())
    }
}
