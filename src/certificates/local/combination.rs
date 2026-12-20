//! Linear combinations of differences of ACIR equations. A product has its
//! own column Δ(x*y), never Δx*Δy. Free columns must cancel exactly.
use super::{F, Known, Step, Trace, Witness, math, pair};
use crate::{
    field::{field_modulus, to_biguint},
    weighted::residue,
};
use acir::{
    AcirField,
    circuit::{Circuit, Opcode},
    native_types::Expression,
};
use color_eyre::eyre::{Result, bail, ensure};
use std::collections::{BTreeMap, BTreeSet};

pub(super) mod digits;

pub(super) const MAX_SOURCES: usize = 64;
const MAX_COLUMNS: usize = 256;
const MAX_PIVOTS: usize = 8192;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
enum Column {
    Product(Witness, Witness),
    Wire(Witness),
}

type Terms = BTreeMap<Column, F>;

fn add<K: Ord + Copy>(map: &mut BTreeMap<K, F>, key: K, value: F) {
    let v = map.entry(key).or_insert(F::zero());
    *v += value;
    if v.is_zero() {
        map.remove(&key);
    }
}

fn accumulate(sum: &mut Terms, e: &Expression<F>, known: &Known, scale: F) {
    for &(k, w) in &e.linear_combinations {
        if !known.wires.contains(&w) {
            add(sum, Column::Wire(w), scale * k);
        }
    }
    for &(k, x, y) in &e.mul_terms {
        let (a, b) = pair(x, y);
        if !(known.wires.contains(&a) && known.wires.contains(&b)
            || known.products.contains(&(a, b)))
        {
            add(sum, Column::Product(a, b), scale * k);
        }
    }
}

/// No elimination, scheduling or caller-supplied target during replay.
/// Each consumer checks the resulting support and coefficients.
fn reconstruct(c: &Circuit<F>, known: &Known, sources: &[(usize, String)]) -> Result<Terms> {
    ensure!(
        (1..=MAX_SOURCES).contains(&sources.len()),
        "invalid combination size"
    );
    let modulus = field_modulus();
    let mut sum = Terms::new();
    let mut previous = None;
    for (id, value) in sources {
        ensure!(previous.is_none_or(|p| p < *id), "unordered combination");
        previous = Some(*id);
        let Some(Opcode::AssertZero(e)) = c.opcodes.get(*id) else {
            bail!("expected AssertZero in combination")
        };
        let k = residue(value, &modulus)?;
        ensure!(!k.is_zero(), "zero combination factor");
        accumulate(&mut sum, e, known, k);
    }
    Ok(sum)
}

pub(super) fn check(
    c: &Circuit<F>,
    known: &Known,
    sources: &[(usize, String)],
    trace: Option<&Trace>,
) -> Result<Witness> {
    let mut sum = reconstruct(c, known, sources)?;
    let Some((Column::Wire(w), k)) = sum.pop_first() else {
        bail!("combination does not isolate a wire")
    };
    ensure!(
        sum.is_empty() && k == F::one(),
        "invalid combination residual"
    );
    if let Some(t) = trace {
        for (id, _) in sources {
            math::equation(t, c, *id);
        }
        let expr = sources
            .iter()
            .map(|(i, k)| format!("{k}*ΔE{i}"))
            .collect::<Vec<_>>()
            .join(" + ");
        t.log(4, "combination", format_args!("{expr} => Δw{} = 0", w.0));
    }
    Ok(w)
}

struct Row {
    terms: Terms,
    sources: BTreeMap<usize, F>,
}

impl Row {
    fn normalize(&mut self, k: F) {
        if k != F::one() {
            let inv = k.inverse();
            for v in self.terms.values_mut().chain(self.sources.values_mut()) {
                *v = *v * inv;
            }
        }
    }

    fn weights(&self) -> Vec<(usize, String)> {
        self.sources
            .iter()
            .map(|(&id, &v)| (id, to_biguint(v).to_string()))
            .collect()
    }

    fn subtract(&mut self, scale: F, pivot: &Self, fuel: &mut usize) -> Option<()> {
        *fuel = fuel.checked_sub(pivot.terms.len() + pivot.sources.len() + 1)?;
        for (&key, &k) in &pivot.terms {
            add(&mut self.terms, key, -scale * k);
        }
        for (&id, &k) in &pivot.sources {
            add(&mut self.sources, id, -scale * k);
        }
        (self.terms.len() <= MAX_COLUMNS && self.sources.len() <= MAX_SOURCES).then_some(())
    }
}

/// The pivot column is implicit with coefficient 1. Reduce tails in
/// increasing order, retaining every column without a pivot as a free term.
pub(super) fn find(
    c: &Circuit<F>,
    known: &Known,
    pending: &BTreeSet<Witness>,
    fuel: &mut usize,
) -> Vec<(Witness, Step)> {
    let mut basis = BTreeMap::<Column, Row>::new();
    for (id, op) in c.opcodes.iter().enumerate() {
        let Opcode::AssertZero(e) = op else { continue };
        let cost = 1 + e.mul_terms.len() + e.linear_combinations.len();
        *fuel = fuel.saturating_sub(cost);
        if *fuel == 0 || basis.len() >= MAX_PIVOTS {
            break;
        }
        let mut terms = Terms::new();
        accumulate(&mut terms, e, known, F::one());
        if terms.is_empty() {
            continue;
        }
        let mut row = Row {
            terms,
            sources: BTreeMap::from([(id, F::one())]),
        };
        while let Some((key, k)) = row.terms.pop_last() {
            if let Some(pivot) = basis.get(&key) {
                if row.subtract(k, pivot, fuel).is_none() {
                    break;
                }
            } else {
                row.normalize(k);
                basis.insert(key, row);
                break;
            }
        }
    }
    let mut out = vec![];
    let mut reduced = BTreeMap::new();
    let mut remaining = pending.len();
    'pivot: for (key, mut row) in basis {
        let mut free = Terms::new();
        while let Some((col, k)) = row.terms.pop_last() {
            if let Some(other) = reduced.get(&col) {
                if row.subtract(k, other, fuel).is_none()
                    || free.len() + row.terms.len() > MAX_COLUMNS
                {
                    continue 'pivot;
                }
            } else {
                free.insert(col, k);
            }
        }
        if free.is_empty()
            && let Column::Wire(w) = key
        {
            let combination = row.weights();
            out.push((w, Step::Combination { combination }));
            // Each column has a single pivot. Later rows cannot alter a
            // reduced prefix. The scheduler consumes the pending returns
            // first and stops immediately once it has all of them.
            if pending.contains(&w) {
                remaining -= 1;
                if remaining == 0 {
                    break;
                }
            }
        }
        row.terms = free;
        reduced.insert(key, row);
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::array;

    // Independent rank oracle via integer minors. All absolute minors are
    // <= 2 on these binary matrices, so zero agrees with the ACIR field.
    fn rank(m: [[i32; 3]; 3]) -> u8 {
        let [[a, b, c], [d, e, f], [g, h, i]] = m;
        if a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g) != 0 {
            return 3;
        }
        for r in 0..3 {
            for j in 0..3 {
                let s = (r + 1) % 3;
                let k = (j + 1) % 3;
                if m[r][j] * m[s][k] != m[r][k] * m[s][j] {
                    return 2;
                }
            }
        }
        u8::from(m.iter().flatten().any(|&v| v != 0))
    }

    #[test]
    fn early_stop_only_after_every_requested_pivot() {
        let mut c = Circuit::default();
        for i in 0..32 {
            let mut row = Expression::default();
            for j in 0..32 {
                row.push_addition_term(if i == j { F::from(2u32) } else { F::one() }, Witness(j));
            }
            c.opcodes.push(Opcode::AssertZero(row));
        }
        let known = Known::default();
        let mut full = 2_000_000;
        let mut short = full;
        let all = find(&c, &known, &BTreeSet::new(), &mut full);
        let first = find(&c, &known, &[Witness(0)].into(), &mut short);
        assert!(short > full);
        assert_eq!(all.len(), 32);
        assert_eq!(first.len(), 1);
        assert_eq!(first[0].0, Witness(0));
        assert_eq!(
            serde_json::to_vec(&first).unwrap(),
            serde_json::to_vec(&all[..1]).unwrap()
        );
    }

    #[test]
    fn all_binary_three_by_three_coordinate_proofs_match_minors() {
        let known = Known::default();
        for mask in 0..512 {
            let matrix = array::from_fn(|i| array::from_fn(|j| (mask >> (3 * i + j)) & 1));
            let mut c = Circuit::default();
            for row in matrix {
                let mut e = Expression::default();
                for (j, a) in row.into_iter().enumerate() {
                    if a != 0 {
                        e.push_addition_term(F::one(), Witness(j as u32));
                    }
                }
                c.opcodes.push(Opcode::AssertZero(e));
            }
            let mut actual = BTreeSet::new();
            let mut fuel = 10000;
            let full = find(&c, &known, &BTreeSet::new(), &mut fuel);
            for subset in 1..8 {
                let pending = (0..3)
                    .filter(|i| subset & (1 << i) != 0)
                    .map(Witness)
                    .collect::<BTreeSet<_>>();
                let mut left = 10000;
                let prefix = find(&c, &known, &pending, &mut left);
                assert!(left >= fuel);
                assert_eq!(
                    serde_json::to_vec(&prefix).unwrap(),
                    serde_json::to_vec(&full[..prefix.len()]).unwrap()
                );
                if prefix.len() < full.len() {
                    assert!(
                        pending
                            .iter()
                            .all(|goal| prefix.iter().any(|(w, _)| w == goal))
                    );
                }
            }
            for (w, step) in full {
                let Step::Combination { combination } = step else {
                    panic!()
                };
                assert_eq!(check(&c, &known, &combination, None).unwrap(), w);
                assert!(actual.insert(w));
            }
            // Coordinate j vanishes on the kernel iff column j is independent
            // of all other columns. This also covers rank-deficient systems.
            for j in 0..3 {
                let mut rest = matrix;
                for row in &mut rest {
                    row[j] = 0;
                }
                assert_eq!(
                    actual.contains(&Witness(j as u32)),
                    rank(rest) < rank(matrix),
                    "matrix={matrix:?} column={j}"
                );
            }
        }
    }
}
