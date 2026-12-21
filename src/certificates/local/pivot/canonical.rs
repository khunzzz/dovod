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
    constants: &'a Values,
    values: Values,
    trail: Vec<Witness>,
}

impl Branch<'_> {
    fn value(&self, w: Witness) -> Option<F> {
        self.values
            .get(&w)
            .or_else(|| self.constants.get(&w))
            .copied()
    }

    // At a fixed prefix, a*b + k*x + c = 0 leaves at most two values
    // for x when b is a bit. Exclude a bit value only if its forced x
    // is out of range. The surviving bit belongs solely to this branch.
    fn forced_bit(&self, row: &Row) -> Option<(Witness, F)> {
        if row.terms.len() != 2 {
            return None;
        }
        let (&first, &a) = row.terms.first_key_value()?;
        let (&last, &k) = row.terms.last_key_value()?;
        let (bit, coeff, other, scale) = if self.bounds.upper(first)?.is_one() {
            (first, a, last, k)
        } else if self.bounds.upper(last)?.is_one() {
            (last, k, first, a)
        } else {
            return None;
        };
        let max = self.bounds.upper(other)?;
        let inverse = -scale.inverse();
        for b in [F::zero(), F::one()] {
            let x = (row.constant + coeff * b) * inverse;
            if to_biguint(x) > *max {
                return Some((bit, F::one() - b));
            }
        }
        None
    }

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
        if let Some(old) = self.value(w) {
            return Some(old != v);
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
                let Some(row) = Row::reduce(e, |x| self.value(x)) else {
                    continue;
                };
                if let Some((x, value)) = row.singleton().or_else(|| self.forced_bit(&row)) {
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

    // A wide digit can have billions of possible excesses. In an adjacent
    // linear residual replace w by low + t, 0 <= t <= upper - low. The box
    // belongs to this single test, not to the prefix or the other digits.
    fn excludes_interval(
        &self,
        w: Witness,
        low: &BigUint,
        upper: &BigUint,
        fuel: &mut usize,
    ) -> Option<bool> {
        if let Some(value) = self.value(w) {
            return Some(to_biguint(value) < *low);
        }
        let span = upper - low;
        let offset = F::from_be_bytes_reduce(&low.to_bytes_be());
        for &id in self.index.sites(signal_for(w)) {
            *fuel = fuel.checked_sub(1)?;
            if id == self.skip {
                continue;
            }
            let Opcode::AssertZero(e) = &self.c.opcodes[id] else {
                continue;
            };
            *fuel = fuel.checked_sub(e.linear_combinations.len() + e.mul_terms.len())?;
            let Some(mut row) = Row::reduce(e, |x| self.value(x)) else {
                continue;
            };
            if let Some(&k) = row.terms.get(&w) {
                row.constant += offset * k;
                if row.impossible_with(
                    |x| {
                        if x == w {
                            Some(&span)
                        } else {
                            self.bounds.upper(x)
                        }
                    },
                    true,
                ) {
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
        prefix_only: bool,
    ) -> Option<Vec<Witness>> {
        let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
            return None;
        };
        if e.linear_combinations.len() < 3 || *fuel == 0 {
            return None;
        }
        let row = super::super::residual(c, id, known)?;
        if row.len() < 3 || row.iter().any(|&(w, _)| bounds.upper(w).is_none()) {
            return None;
        }
        // Normalize the entire residual by one nonzero scalar. The choice
        // is only a heuristic. Never flip signs of individual coefficients.
        let p = field_modulus();
        let &(_, scale) = row.iter().min_by_key(|&&(_, k)| {
            let a = to_biguint(k);
            (&p - &a).min(a)
        })?;
        let inverse = scale.inverse();
        let mut digits: Vec<_> = row
            .into_iter()
            .map(|(w, k)| (to_biguint(k * inverse), w))
            .collect();
        digits.sort_unstable();
        let mut width = BigUint::zero();
        for (weight, w) in &digits {
            // The largest differing digit must dominate all smaller ones.
            if weight <= &width {
                return None;
            }
            width += weight * bounds.upper(*w)?;
        }
        // Leave ordinary packings to the established Digits search. Replay
        // also accepts old Canonical steps with tighter-than-usual ranges.
        if prefix_only && width < p {
            return None;
        }
        let mut branch = Branch {
            c,
            bounds,
            index: self.index,
            skip: id,
            constants: self.constants(c),
            values: Values::new(),
            trail: vec![],
        };
        let mut remaining = p - BigUint::one();
        for (weight, w) in digits.iter().rev() {
            if width <= remaining {
                break;
            }
            let upper = bounds.upper(*w)?;
            let limit = &remaining / weight;
            if &limit > upper {
                break;
            }
            if &limit < upper {
                let low = &limit + BigUint::one();
                let excess = upper - &limit;
                // Keep the original small-domain traversal and its budget.
                // For larger tails prove the entire interval impossible.
                if let Some(count) = excess.to_u8() {
                    let mark = branch.trail.len();
                    let mut value = F::from_be_bytes_reduce(&low.to_bytes_be());
                    for _ in 0..count {
                        if !branch.contradicts(*w, value, fuel)? {
                            return None;
                        }
                        branch.rollback(mark);
                        value += F::one();
                    }
                } else if !branch.excludes_interval(*w, &low, upper, fuel)? {
                    return None;
                }
            }
            // Smaller values leave room for every lower digit. Only the
            // equality case needs the remainder and its forced assignments.
            let value = F::from_be_bytes_reduce(&limit.to_bytes_be());
            if branch.contradicts(*w, value, fuel)? {
                break;
            }
            remaining %= weight;
            width -= weight * upper;
        }
        Some(digits.into_iter().map(|(_, w)| w).collect())
    }
}
