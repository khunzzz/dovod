//! An incomplete decision procedure for identities of the reference functions.
//! Atoms denote actual functions on the domain, not free proof variables.
//! Drop a product only via identities valid for every point of that domain.
use super::*;
use crate::{certificates::polynomial::add, field::to_biguint};
use num_bigint::BigUint;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub(super) enum Atom {
    One,
    Slot(usize),
    High(usize),
    Inverse(usize),
    IsZero(usize),
}
use Atom::*;
pub(super) type Form = BTreeMap<Atom, F>;
pub(super) type Values = BTreeMap<Witness, Form>;

fn unit(a: Atom) -> Form {
    BTreeMap::from([(a, F::one())])
}

fn scale_into(out: &mut Form, v: &Form, k: F) {
    for (&a, &b) in v {
        add(out, a, k * b);
    }
}
fn low(i: usize) -> Form {
    BTreeMap::from([(Slot(i), F::one()), (High(i), -radix())])
}
pub(super) fn radix() -> F {
    F::from(1u128 << 64)
}

pub(super) struct Model {
    pub(super) divisions: BTreeMap<(usize, usize), usize>,
    products: BTreeMap<(usize, usize), usize>,
    nonzero: BTreeSet<usize>,
    slots: usize,
    // Strip the constant term. For each shape, one proven offset and
    // the maximum of the resulting unsigned value on the domain.
    ranges: BTreeMap<Form, (F, BigUint)>,
}

impl Model {
    pub(super) fn new(spec: &Spec, case: &Case, mask: usize) -> Result<(Self, Values)> {
        let mut m = Self {
            divisions: BTreeMap::new(),
            products: BTreeMap::new(),
            nonzero: BTreeSet::new(),
            slots: spec.inputs.len(),
            ranges: BTreeMap::new(),
        };
        let mut names = BTreeMap::new();
        let mut initial = Values::new();
        for (i, (name, w)) in spec.inputs.iter().enumerate() {
            ensure!(
                !name.is_empty() && names.insert(name, i).is_none(),
                "duplicate or empty input name"
            );
            initial.insert(Witness(*w), unit(Slot(i)));
        }
        for (i, &w) in spec.selectors.iter().enumerate() {
            initial.insert(
                Witness(w),
                if mask & (1 << i) == 0 {
                    Form::new()
                } else {
                    unit(One)
                },
            );
        }
        for (numerator, denominator, q, r) in &case.divisions {
            let x = *names
                .get(numerator)
                .ok_or_else(|| eyre!("undefined numerator"))?;
            let d = *names
                .get(denominator)
                .ok_or_else(|| eyre!("undefined divisor"))?;
            ensure!(d < spec.inputs.len(), "divisor must be an input");
            m.nonzero.insert(d);
            // Repeated divisions with the same operands share their results.
            let i = *m.divisions.entry((x, d)).or_insert_with(|| {
                let i = m.slots;
                m.slots += 2;
                i
            });
            m.products.insert((d, i), x);
            for (name, id) in [(q, i), (r, i + 1)] {
                ensure!(
                    !name.is_empty() && names.insert(name, id).is_none(),
                    "duplicate or empty result name"
                );
            }
        }
        for (name, w) in &case.outputs {
            let i = *names.get(name).ok_or_else(|| eyre!("undefined output"))?;
            initial.insert(Witness(*w), unit(Slot(i)));
        }
        // Induction on the DAG: x,d < 2^bits and d>=1 imply q<=x,
        // r<d and 0<=d-r-1<d. High and low use base 2^64.
        let max = |bits: u32| (BigUint::from(1u32) << bits) - 1u32;
        m.ranges
            .insert(Form::new(), (F::zero(), BigUint::default()));
        for i in 0..m.slots {
            for (form, bits) in [
                (unit(Slot(i)), spec.bits),
                (unit(High(i)), spec.bits.saturating_sub(64)),
                (low(i), spec.bits.min(64)),
                (unit(IsZero(i)), 1),
            ] {
                m.ranges.insert(form, (F::zero(), max(bits)));
            }
        }
        for (&(_, d), &q) in &m.divisions {
            let slack = BTreeMap::from([(Slot(d), F::one()), (Slot(q + 1), -F::one())]);
            m.ranges.insert(slack, (-F::one(), max(spec.bits)));
        }
        Ok((m, initial))
    }

    // Distinct divisor inputs are independent. Selector masks are
    // disjoint even when they happen to have identical reference DAGs.
    pub(super) fn domain_size(&self, spec: &Spec) -> BigUint {
        let n = BigUint::from(1u32) << spec.bits;
        let positive = self.nonzero.len() as u32;
        n.pow(spec.inputs.len() as u32 - positive) * (n - 1u32).pow(positive)
    }

    pub(super) fn in_range(&self, v: &Form, bits: u32) -> bool {
        let mut key = v.clone();
        let offset = key.remove(&One).unwrap_or(F::zero());
        self.ranges.get(&key).is_some_and(|(base, max)| {
            // The unsigned representative of the shift must fit too.
            (max + to_biguint(offset - *base)).bits() <= u64::from(bits)
        })
    }

    fn product(&self, out: &mut Form, a: Atom, b: Atom, k: F) -> Option<()> {
        if a == One || b == One {
            add(out, if a == One { b } else { a }, k);
            return Some(());
        }
        for (x, y) in [(a, b), (b, a)] {
            match (x, y) {
                (Slot(i), Inverse(j)) if i == j => {
                    // Total inverse returns zero at zero. Nonzero is a
                    // precondition ONLY for divisors active in this case.
                    add(out, One, k);
                    if !self.nonzero.contains(&i) {
                        add(out, IsZero(i), -k);
                    }
                    return Some(());
                }
                (Slot(i) | Inverse(i), IsZero(j)) if i == j => return Some(()),
                (IsZero(i), IsZero(j)) if i == j => {
                    add(out, x, k);
                    return Some(());
                }
                (Slot(d), Slot(q)) => {
                    if let Some(&n) = self.products.get(&(d, q)) {
                        add(out, Slot(n), k);
                        add(out, Slot(q + 1), -k);
                        return Some(());
                    }
                }
                (High(d), High(q)) if self.products.contains_key(&(d, q)) => {
                    // d*q <= n < 2^128 rules out d,q >= 2^64 together.
                    return Some(());
                }
                _ => {}
            }
        }
        None
    }

    // Only linear forms survive a reduction. Any unreduced quadratic
    // term makes this sufficient test fail closed.
    pub(super) fn evaluate(
        &self,
        e: &Expression<F>,
        values: &Values,
        solve: Option<Witness>,
        work: &mut usize,
    ) -> Option<Form> {
        let mut out = Form::new();
        add(&mut out, One, e.q_c);
        let mut pivot = F::zero();
        for &(k, w) in &e.linear_combinations {
            if Some(w) == solve {
                pivot += k;
                continue;
            }
            let v = values.get(&w)?;
            *work = work.checked_sub(1 + v.len())?;
            scale_into(&mut out, v, k);
        }
        for &(k, x, y) in &e.mul_terms {
            let (left, right) = (values.get(&x)?, values.get(&y)?);
            *work = work.checked_sub(1 + left.len() * right.len())?;
            for (&a, &l) in left {
                for (&b, &r) in right {
                    self.product(&mut out, a, b, k * l * r)?;
                }
            }
        }
        if solve.is_some() {
            if pivot.is_zero() {
                return None;
            }
            let factor = -pivot.inverse();
            for k in out.values_mut() {
                *k = *k * factor;
            }
        }
        (out.len() <= 16).then_some(out)
    }

    pub(super) fn value(
        &self,
        c: &Circuit<F>,
        values: &Values,
        w: Witness,
        recipe: Recipe,
        work: &mut usize,
    ) -> Option<Form> {
        match recipe {
            Recipe::Zero {} => Some(Form::new()),
            Recipe::Slot { slot } if slot < self.slots => Some(unit(Slot(slot))),
            Recipe::High { slot } if slot < self.slots => Some(unit(High(slot))),
            Recipe::Low { slot } if slot < self.slots => Some(low(slot)),
            Recipe::Inverse { slot } if slot < self.slots => Some(unit(Inverse(slot))),
            Recipe::Solve { row } => {
                let Opcode::AssertZero(e) = c.opcodes.get(row)? else {
                    return None;
                };
                self.evaluate(e, values, Some(w), work)
            }
            _ => None,
        }
    }
}
