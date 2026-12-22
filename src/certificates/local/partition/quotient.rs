//! If d is equal in the two solutions and d*q+r is equal without
//! reduction modulo p, 0 <= r < d pins both unknowns simultaneously.
use super::{
    AcirField, BTreeMap, BTreeSet, Bounds, Circuit, Expression, F, Known, Opcode, OpcodeIndex,
    Witness, charge, pair, signal_for,
};
use crate::field::{field_modulus, to_biguint};
use num_bigint::BigUint;

#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Row {
    products: Vec<(F, Witness, Witness)>,
    linear: Vec<(F, Witness)>,
    constant: F,
}

impl Row {
    // All incoming rows have sorted, unique monomials with nonzero weights.
    fn normalize(e: &Expression<F>, changes: &[(F, Witness)], shift: F) -> Option<Self> {
        let mut linear: BTreeMap<_, _> =
            e.linear_combinations.iter().map(|&(k, w)| (w, k)).collect();
        for &(k, w) in changes {
            *linear.entry(w).or_insert(F::zero()) += k;
        }
        linear.retain(|_, k| !k.is_zero());
        let constant = e.q_c + shift;
        let lead = e
            .mul_terms
            .first()
            .map(|t| t.0)
            .or_else(|| linear.values().next().copied())
            .unwrap_or(constant);
        if lead.is_zero() {
            return None;
        }
        let scale = if lead == F::one() || lead == -F::one() {
            lead
        } else {
            lead.inverse()
        };
        Some(Self {
            products: e
                .mul_terms
                .iter()
                .map(|&(k, a, b)| (k * scale, a, b))
                .collect(),
            linear: linear.into_iter().map(|(w, k)| (k * scale, w)).collect(),
            constant: constant * scale,
        })
    }
}

pub(super) struct Rules<'a> {
    c: &'a Circuit<F>,
    index: &'a OpcodeIndex,
    bounds: &'a Bounds,
    rows: BTreeSet<Row>,
    zeros: BTreeSet<(Witness, Witness)>,
    aliases: BTreeMap<Witness, Vec<Witness>>,
    limbs: BTreeMap<Witness, Vec<(Witness, Witness)>>,
}

impl<'a> Rules<'a> {
    pub(super) fn new(c: &'a Circuit<F>, index: &'a OpcodeIndex, bounds: &'a Bounds) -> Self {
        let mut rules = Self {
            c,
            index,
            bounds,
            rows: BTreeSet::new(),
            zeros: BTreeSet::new(),
            aliases: BTreeMap::new(),
            limbs: BTreeMap::new(),
        };
        for op in &c.opcodes {
            let Opcode::AssertZero(e) = op else { continue };
            if let Some(row) = Row::normalize(e, &[], F::zero()) {
                rules.rows.insert(row);
            }
            if !e.q_c.is_zero() {
                continue;
            }
            match (e.mul_terms.as_slice(), e.linear_combinations.as_slice()) {
                (&[(_, x, y)], []) => {
                    rules.zeros.insert(pair(x, y));
                }
                ([], &[(k, x), (l, y)]) if k == -l => {
                    rules.aliases.entry(x).or_default().push(y);
                    rules.aliases.entry(y).or_default().push(x);
                }
                ([], terms) if terms.len() == 3 => {
                    for &(k, x) in terms {
                        for &(l, low) in terms {
                            if k == -l
                                && let Some(&(_, high)) =
                                    terms.iter().find(|t| t.1 != x && t.1 != low)
                            {
                                rules.limbs.entry(x).or_default().push((high, low));
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        rules
    }

    // x = a*h + low, directly or via an equality. Only h=0 => x=low
    // matters. In particular no radix or high-limb width is assumed.
    fn small_if_zero(
        &self,
        x: Witness,
        other: &BigUint,
        r: &BigUint,
        p: &BigUint,
        fuel: &mut usize,
    ) -> Option<Vec<Witness>> {
        let mut highs = vec![];
        for w in std::iter::once(&x).chain(self.aliases.get(&x).into_iter().flatten()) {
            charge(fuel, 1)?;
            for &(h, l) in self.limbs.get(w).into_iter().flatten() {
                charge(fuel, 1)?;
                if self.bounds.upper(l).is_some_and(|lo| lo * other + r < *p) {
                    highs.push(h);
                }
            }
        }
        Some(highs)
    }

    // Divide the whole linear row by the nonzero coefficient k of r.
    // Lift d = r + C + sum(a_i*s_i) to integers. Bound all subtractions
    // strictly below C and the sum of all positive terms strictly below p.
    fn linear_cap(&self, e: &Expression<F>, k: F, d: Witness, p: &BigUint) -> Option<BigUint> {
        if !e.mul_terms.is_empty() || e.q_c.is_zero() || !e.linear_combinations.contains(&(-k, d)) {
            return None;
        }
        let scale = k.inverse();
        let shift = to_biguint(e.q_c * scale);
        let mut cap = shift.clone();
        let mut subtracted = BigUint::default();
        for &(a, w) in &e.linear_combinations {
            if w != d {
                let upper = self.bounds.upper(w)?;
                let weight = to_biguint(a * scale);
                let negative = p - &weight;
                // If C + weight > p, a nonzero wire cannot use the
                // positive lift. The coefficient of r stays +1.
                if negative < shift {
                    subtracted += negative * upper;
                    if subtracted >= shift {
                        return None;
                    }
                } else {
                    cap += weight * upper;
                    if cap >= *p {
                        return None;
                    }
                }
            }
        }
        Some(cap)
    }

    fn bounded(&self, d: Witness, q: Witness, r: Witness, fuel: &mut usize) -> Option<bool> {
        let (Some(qmax), Some(rmax)) = (self.bounds.upper(q), self.bounds.upper(r)) else {
            return Some(false);
        };
        let p = field_modulus();
        let fits = |cap: &BigUint, fuel: &mut usize| {
            let dmax = self.bounds.upper(d).map_or(cap, |m| m.min(cap));
            if dmax * qmax + rmax < p {
                return Some(true);
            }
            if self.zeros.is_empty() {
                return Some(false);
            }
            let dh = self.small_if_zero(d, qmax, rmax, &p, fuel)?;
            let qh = self.small_if_zero(q, dmax, rmax, &p, fuel)?;
            for &a in &dh {
                for &b in &qh {
                    charge(fuel, 1)?;
                    if self.zeros.contains(&pair(a, b)) {
                        return Some(true);
                    }
                }
            }
            Some(false)
        };
        for &id in self.index.sites(signal_for(r)) {
            let Opcode::AssertZero(e) = &self.c.opcodes[id] else {
                continue;
            };
            let size = 1 + e.linear_combinations.len() + e.mul_terms.len();
            charge(fuel, size)?;
            let Some(&(k, _)) = e.linear_combinations.iter().find(|t| t.1 == r) else {
                continue;
            };
            if let Some(cap) = self.linear_cap(e, k, d, &p)
                && fits(&cap, fuel)?
            {
                return Some(true);
            }
            for &(l, s) in &e.linear_combinations {
                if k != l || s == r || s == d {
                    continue;
                }
                let Some(smax) = self.bounds.upper(s) else {
                    continue;
                };
                let cap = rmax + smax + 1u32;
                if cap >= p {
                    continue;
                }
                // e - k*(r+s+1-d) is zero identically or another ACIR
                // equation up to scale (including ALL nonlinear terms).
                charge(fuel, size)?;
                if let Some(row) = Row::normalize(e, &[(-k, r), (-k, s), (k, d)], -k)
                    && !self.rows.contains(&row)
                {
                    continue;
                }
                if fits(&cap, fuel)? {
                    return Some(true);
                }
            }
        }
        Some(false)
    }

    pub(super) fn prove(
        &self,
        e: &Expression<F>,
        known: &Known,
        fuel: &mut usize,
    ) -> Option<Option<(Witness, Witness)>> {
        let has = |w: &Witness| known.wires.contains(w);
        let mut products = e.mul_terms.iter().filter(|(_, a, b)| !has(a) || !has(b));
        let mut linear = e.linear_combinations.iter().filter(|(_, w)| !has(w));
        let (Some(&(k, x, y)), Some(&(l, r))) = (products.next(), linear.next()) else {
            return Some(None);
        };
        if k != l || products.next().is_some() || linear.next().is_some() {
            return Some(None);
        }
        let (d, q) = if has(&x) { (x, y) } else { (y, x) };
        if has(&d) && q != r && self.bounded(d, q, r, fuel)? {
            return Some(Some((q, r)));
        }
        Some(None)
    }
}
