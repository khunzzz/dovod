//! Equalities within one execution. Equality of differences alone never
//! authorizes replacing a factor of a product.
use super::{AcirField, BTreeMap, Expansion, F, Opcode, Witness};
use acir::native_types::Expression;
use std::collections::HashMap;

#[derive(Default)]
struct Copies(BTreeMap<Witness, Witness>);

impl Copies {
    fn root(&mut self, mut w: Witness) -> Witness {
        while let Some(&next) = self.0.get(&w) {
            if let Some(&grandparent) = self.0.get(&next) {
                self.0.insert(w, grandparent);
            }
            w = next;
        }
        w
    }

    fn join(&mut self, x: Witness, y: Witness) -> bool {
        let (x, y) = (self.root(x), self.root(y));
        if x == y {
            return false;
        }
        self.0.insert(x.max(y), x.min(y));
        true
    }

    // Isolate the chosen term. Other occurrences, including in products,
    // stay on the right, so even self-referential equalities are safe.
    fn expression(&mut self, e: &Expression<F>, index: usize, k: F) -> Expression<F> {
        let mut rhs = e.clone();
        rhs.linear_combinations.swap_remove(index);
        rhs.q_c = -k * rhs.q_c;
        for (c, x) in &mut rhs.linear_combinations {
            *x = self.root(*x);
            *c = -k * *c;
        }
        for (c, x, y) in &mut rhs.mul_terms {
            let (a, b) = (self.root(*x), self.root(*y));
            (*x, *y) = (a.min(b), a.max(b));
            *c = -k * *c;
        }
        rhs.linear_combinations.sort_unstable();
        rhs.mul_terms.sort_unstable();
        rhs
    }
}

pub(super) fn normalize_products(data: &mut Expansion) {
    let mut copies = Copies::default();
    for op in &data.rows.opcodes {
        if let Opcode::AssertZero(e) = op
            && e.q_c.is_zero()
            && e.mul_terms.is_empty()
            && let &[(k, x), (l, y)] = e.linear_combinations.as_slice()
            && !k.is_zero()
            && k == -l
        {
            copies.join(x, y);
        }
    }
    // A table maps fully compared expressions to their first witnesses.
    // Rebuild it on the next pass to expose deeper common subexpressions.
    let mut fuel = 250_000usize;
    'passes: for _ in 0..8 {
        let mut table = HashMap::new();
        let mut changed = false;
        for (path, op) in data.paths.iter().zip(&data.rows.opcodes) {
            let Opcode::AssertZero(e) = op else { continue };
            // For an inactive call all its synthetic symbols are zero.
            // A nonhomogeneous equation then only holds in differences.
            if !e.q_c.is_zero() && path.len() > 1 && data.conditional_sites.contains(&path[0]) {
                continue;
            }
            let width = e.linear_combinations.len() + e.mul_terms.len();
            for (index, &(k, w)) in e.linear_combinations.iter().enumerate() {
                if k != F::one() && k != -F::one() {
                    continue;
                }
                let Some(left) = fuel.checked_sub(width + 1) else {
                    break 'passes;
                };
                fuel = left;
                let rhs = copies.expression(e, index, k);
                let other = *table.entry(rhs).or_insert(w);
                changed |= copies.join(w, other);
            }
        }
        if !changed {
            break;
        }
    }
    merge_polynomials(data, &mut copies);
    for op in &mut data.rows.opcodes {
        if let Opcode::AssertZero(e) = op {
            for (_, x, y) in &mut e.mul_terms {
                *x = copies.root(*x);
                *y = copies.root(*y);
            }
        }
    }
}

// Treat the ports of each call as formal variables. Different expression
// trees may agree by distributivity even when they have no common subtree.
// Never assign a guessed value to an unconstrained internal witness.
type Polynomial = BTreeMap<Vec<Witness>, F>;

fn definition(
    e: &Expression<F>,
    copies: &mut Copies,
    forms: &BTreeMap<Witness, Polynomial>,
    fuel: &mut usize,
) -> Option<(Witness, Polynomial)> {
    use crate::certificates::polynomial::add;
    let mut output = None;
    for &(k, w) in &e.linear_combinations {
        let w = copies.root(w);
        if !forms.contains_key(&w) {
            if output.is_some() || (k != F::one() && k != -F::one()) {
                return None;
            }
            output = Some((w, -k));
        }
    }
    let (out, scale) = output?;
    let mut sum = Polynomial::new();
    add(&mut sum, vec![], scale * e.q_c);
    for &(k, w) in &e.linear_combinations {
        let w = copies.root(w);
        if w == out {
            continue;
        }
        let rhs = forms.get(&w)?;
        *fuel = fuel.checked_sub(rhs.len())?;
        for (m, &a) in rhs {
            add(&mut sum, m.clone(), scale * k * a);
        }
    }
    for &(k, x, y) in &e.mul_terms {
        let left = forms.get(&copies.root(x))?;
        let right = forms.get(&copies.root(y))?;
        *fuel = fuel.checked_sub(left.len() * right.len())?;
        for (a, &u) in left {
            for (b, &v) in right {
                if a.len() + b.len() > 8 {
                    return None;
                }
                let mut m = a.clone();
                m.extend_from_slice(b);
                m.sort_unstable();
                add(&mut sum, m, scale * k * u * v);
                if sum.len() > 64 {
                    return None;
                }
            }
        }
    }
    (sum.len() <= 64).then_some((out, sum))
}

fn merge_polynomials(data: &Expansion, copies: &mut Copies) {
    if data.ports.len() > 4096 || data.paths.len() > 8192 {
        return;
    }
    let mut forms = BTreeMap::new();
    let mut table = HashMap::new();
    for &w in &data.ports {
        let w = copies.root(w);
        let value = Polynomial::from([(vec![w], F::one())]);
        forms.insert(w, value.clone());
        table.insert(value, w);
    }
    let mut fuel = 200_000usize;
    for _ in 0..4 {
        let before = forms.len();
        for (path, op) in data.paths.iter().zip(&data.rows.opcodes) {
            let Opcode::AssertZero(e) = op else { continue };
            if !e.q_c.is_zero() && path.len() > 1 && data.conditional_sites.contains(&path[0]) {
                continue;
            }
            let Some(left) = fuel.checked_sub(1 + e.linear_combinations.len() + e.mul_terms.len())
            else {
                return;
            };
            fuel = left;
            if let Some((w, p)) = definition(e, copies, &forms, &mut fuel) {
                let other = *table.entry(p.clone()).or_insert(w);
                forms.insert(w, p);
                copies.join(w, other);
            }
        }
        if forms.len() == before {
            break;
        }
    }
}
