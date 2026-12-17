//! Sparse rows for the producer. Replay uses the independent u32 exponent
//! arithmetic of `weighted`, not the elimination or projection below.
use crate::{
    field::to_biguint,
    weighted::schema::{Coefficient, Terms},
};
use acir::{AcirField, FieldElement as F};
use std::collections::BTreeMap;

pub(super) type Powers = Vec<u16>;
pub(super) type Poly = BTreeMap<Powers, F>;

pub(super) fn add<K: Ord>(row: &mut BTreeMap<K, F>, key: K, value: F) {
    use std::collections::btree_map::Entry;
    if value.is_zero() {
        return;
    }
    match row.entry(key) {
        Entry::Vacant(v) => {
            v.insert(value);
        }
        Entry::Occupied(mut v) => {
            *v.get_mut() += value;
            if v.get().is_zero() {
                v.remove();
            }
        }
    }
}

pub(super) fn variable(width: usize, index: usize) -> Powers {
    let mut powers = vec![0; width];
    powers[index] = 1;
    powers
}

// Both factors are constructed locally and have degree at most four. Never
// call this with exponents from an untrusted proof.
pub(super) fn product(a: &[u16], b: &[u16]) -> Powers {
    debug_assert_eq!(a.len(), b.len());
    a.iter().zip(b).map(|(x, y)| x + y).collect()
}

pub(super) fn input_only(powers: &[u16], inputs: usize) -> bool {
    powers[inputs..].iter().all(|&d| d == 0)
}

pub(super) fn encode(row: &Poly) -> Terms {
    row.iter()
        .map(|(m, c)| (Coefficient::Residue(to_biguint(*c).to_string()), m.clone()))
        .collect()
}
