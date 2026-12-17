//! Sparse elimination with provenance. Only independent columns get a slot.
use super::{Budget, Poly, Powers, add};
use acir::{AcirField, FieldElement as F};
use color_eyre::eyre::{Result, ensure};
use std::collections::BTreeMap;

type Combination = BTreeMap<usize, F>;
struct Pivot {
    image: Poly,
    origin: Combination,
}
#[derive(Default)]
pub(super) struct Basis {
    rows: BTreeMap<Powers, Pivot>,
    entries: usize,
}

fn subtract<K: Clone + Ord>(to: &mut BTreeMap<K, F>, from: &BTreeMap<K, F>, k: F) {
    for (key, &coefficient) in from {
        add(to, key.clone(), -(k * coefficient));
    }
}

impl Basis {
    // Invariant: image = initial image + sum(origin_delta[j] * source[j]).
    fn reduce(
        &self,
        image: &mut Poly,
        origin: &mut Combination,
        budget: &mut Budget,
    ) -> Result<()> {
        while let Some((key, &k)) = image.last_key_value() {
            let Some(pivot) = self.rows.get(key) else {
                break;
            };
            budget.charge(pivot.image.len() + pivot.origin.len())?;
            subtract(image, &pivot.image, k);
            subtract(origin, &pivot.origin, k);
        }
        Ok(())
    }

    pub(super) fn insert(
        &mut self,
        mut image: Poly,
        slot: usize,
        budget: &mut Budget,
    ) -> Result<bool> {
        let mut origin = Combination::from([(slot, F::one())]);
        self.reduce(&mut image, &mut origin, budget)?;
        let Some((key, &k)) = image.last_key_value() else {
            return Ok(false);
        };
        let key = key.clone();
        self.entries += image.len() + origin.len();
        ensure!(self.entries <= 100_000, "synthesis basis limit exceeded");
        let inverse = k.inverse();
        for c in image.values_mut().chain(origin.values_mut()) {
            *c = *c * inverse;
        }
        self.rows.insert(key, Pivot { image, origin });
        Ok(true)
    }

    pub(super) fn solve(&self, mut goal: Poly, budget: &mut Budget) -> Result<Option<Combination>> {
        let mut origin = Combination::new();
        self.reduce(&mut goal, &mut origin, budget)?;
        if !goal.is_empty() {
            return Ok(None);
        }
        for k in origin.values_mut() {
            *k = -*k;
        }
        Ok(Some(origin))
    }
}
