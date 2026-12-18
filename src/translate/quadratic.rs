//! Sufficient positive proof for small arithmetic circuits. Never infer a negative.
//!
//! Work in the vector space of polynomials of degree <= 2 modulo the *subspace*
//! of input-only polynomials. Only project after multiplying an original row.
//! If y is in the projected span, then y - h(inputs) = sum c_i m_i E_i.
//! E_i are original AssertZero rows; m_i is 1 or (for affine E_i) one wire.
use super::ir::{signal_for, to_biguint};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode},
    native_types::Witness,
};
use std::collections::{BTreeMap, BTreeSet};

// DOVOD signal zero is the constant 1, not ACIR witness zero.
type Monomial = (usize, usize);
type Source = (usize, usize); // opcode index, multiplier signal
type Sparse = BTreeMap<(usize, usize), F>;
const MAX_WIRES: usize = 32;
const MAX_ROWS: usize = 192;
const MAX_TERMS: usize = 512;

#[derive(Debug, serde::Serialize, serde::Deserialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Factor {
    pub(crate) opcode: usize,
    pub(crate) multiplier_witness: Option<u32>,
    pub(crate) coefficient: String,
}

fn add(row: &mut Sparse, key: (usize, usize), value: F) {
    let sum = row.get(&key).copied().unwrap_or_else(F::zero) + value;
    if sum.is_zero() {
        row.remove(&key);
    } else {
        row.insert(key, sum);
    }
}
fn accumulate(row: &mut Sparse, other: &Sparse, factor: F) {
    for (&key, &value) in other {
        add(row, key, factor * value);
    }
}
fn pair(a: usize, b: usize) -> Monomial {
    (a.min(b), a.max(b))
}

fn generators(c: &Circuit<F>) -> Option<BTreeMap<Source, Sparse>> {
    if c.opcodes.len() > 64 {
        return None;
    }
    let mut wires = BTreeSet::new();
    let mut rows = BTreeMap::new();
    let mut terms = 0;
    for (i, op) in c.opcodes.iter().enumerate() {
        let Opcode::AssertZero(e) = op else {
            return None;
        };
        terms += e.linear_combinations.len() + e.mul_terms.len() + 1;
        if terms > MAX_TERMS {
            return None;
        }
        let mut row = Sparse::new();
        add(&mut row, (0, 0), e.q_c);
        for &(a, w) in &e.linear_combinations {
            add(&mut row, (0, signal_for(w)), a);
        }
        for &(a, u, v) in &e.mul_terms {
            add(&mut row, pair(signal_for(u), signal_for(v)), a);
        }
        for &(a, b) in row.keys() {
            wires.extend([a, b]);
        }
        rows.insert((i, 0), row);
    }
    wires.remove(&0);
    if wires.len() > MAX_WIRES {
        return None;
    }
    for i in 0..c.opcodes.len() {
        let base = &rows[&(i, 0)];
        if base.is_empty() || base.keys().any(|&(a, _)| a != 0) {
            continue;
        }
        if rows.len() + wires.len() > MAX_ROWS {
            return None;
        }
        let base = base.clone();
        for &v in &wires {
            let mut lifted = Sparse::new();
            for (&(_, w), &a) in &base {
                add(&mut lifted, pair(w, v), a);
            }
            rows.insert((i, v), lifted);
        }
    }
    Some(rows)
}

#[derive(Default)]
struct Basis {
    pivots: BTreeMap<Monomial, (Sparse, Sparse)>,
    visits: usize,
}
impl Basis {
    fn reduce(&mut self, row: &mut Sparse, proof: &mut Sparse) -> Option<()> {
        while let Some((&key, &a)) = row.last_key_value() {
            let Some((pivot, origin)) = self.pivots.get(&key) else {
                break;
            };
            self.visits += pivot.len() + origin.len();
            if self.visits > 200_000 {
                return None;
            }
            accumulate(row, pivot, -a);
            accumulate(proof, origin, -a);
        }
        Some(())
    }
    fn insert(&mut self, mut row: Sparse, source: Source) -> Option<()> {
        let mut proof = Sparse::from([(source, F::one())]);
        self.reduce(&mut row, &mut proof)?;
        if let Some((&key, &a)) = row.last_key_value() {
            let inverse = a.inverse();
            for v in row.values_mut().chain(proof.values_mut()) {
                *v = *v * inverse;
            }
            self.pivots.insert(key, (row, proof));
        }
        Some(())
    }
}

pub(crate) fn prove(
    c: &Circuit<F>,
    fixed: &BTreeSet<usize>,
    targets: &[Witness],
) -> BTreeMap<Witness, Vec<Factor>> {
    let mut results = BTreeMap::new();
    if targets.is_empty() || targets.len() > MAX_WIRES {
        return results;
    }
    let Some(gens) = generators(c) else {
        return results;
    };
    let input_only =
        |(a, b): Monomial| (a == 0 || fixed.contains(&a)) && (b == 0 || fixed.contains(&b));
    let mut basis = Basis::default();
    for (&source, eq) in &gens {
        let mut row = eq.clone();
        row.retain(|&m, _| !input_only(m));
        if basis.insert(row, source).is_none() {
            return results;
        }
    }
    for &w in targets {
        let target = (0, signal_for(w));
        if input_only(target) {
            continue;
        }
        let mut row = Sparse::from([(target, F::one())]);
        let mut proof = Sparse::new();
        if basis.reduce(&mut row, &mut proof).is_none() {
            break;
        }
        if !row.is_empty() {
            continue;
        }
        // Recheck the combination in the original polynomial space. The
        // residual may contain only fixed parameters and the constant.
        let mut residual = Sparse::from([(target, F::one())]);
        for (source, &a) in &proof {
            accumulate(&mut residual, &gens[source], a);
        }
        if residual.keys().all(|&m| input_only(m)) {
            let factors = proof
                .into_iter()
                .map(|((opcode, v), a)| Factor {
                    opcode,
                    multiplier_witness: v.checked_sub(1).map(|i| i as u32),
                    coefficient: to_biguint(-a).to_string(),
                })
                .collect();
            results.insert(w, factors);
        }
    }
    results
}
