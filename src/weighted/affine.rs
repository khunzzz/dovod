//! Exact minimax slack in the affine hull of already verified identities.
//! Rows refer to individual multiplier monomials, not the expanded sum.
use super::{F, Polynomial, Profile};
use crate::field::to_biguint;
use acir::AcirField;
use color_eyre::eyre::{Result, ensure, eyre};
use serde::Serialize;
use std::collections::BTreeMap;

type Label = (usize, Vec<u32>);
type Sparse = Vec<(usize, F)>;
type Row = (u64, Label, Sparse);
pub(super) type Labels = BTreeMap<Label, Sparse>;

struct Choice {
    lambda: Vec<F>,
    dual: Sparse,
    uniform_slack: u64,
}

#[derive(Serialize)]
pub(super) struct Optimum {
    uniform_slack: u64,
    coefficients: Vec<String>,
    costs: Vec<u64>,
    lower_bound: Vec<Contributor>,
}

#[derive(Serialize)]
struct Contributor {
    generator: usize,
    powers: Vec<u32>,
    factor: String,
}

fn sum(v: &[F]) -> F {
    v.iter().fold(F::zero(), |s, &x| s + x)
}
fn dot(row: &Sparse, v: &[F]) -> F {
    row.iter().fold(F::zero(), |s, &(i, x)| s + x * v[i])
}
fn normalize(v: &mut [F], d: F) {
    let inverse = F::one() / d;
    for x in v {
        *x = *x * inverse;
    }
}

fn cost((g, a): &Label, degrees: &[(Polynomial, Vec<u64>)], profile: &Profile, j: usize) -> u64 {
    degrees[*g].1[j]
        + a.iter()
            .zip(&profile.weights)
            .map(|(&x, &w)| u64::from(x) * u64::from(w))
            .sum::<u64>()
}

// For each normalized pivot v_i, row_i(v_i)=1 and all earlier rows vanish
// on it. Solve ones = sum factor_i * row_i backwards in this triangular system.
fn back_substitute(rows: &[Row], pivots: &[(usize, Vec<F>)]) -> Sparse {
    let mut dual = Sparse::new();
    for (i, v) in pivots.iter().rev() {
        let mut factor = sum(v);
        for &(j, c) in &dual {
            factor -= c * dot(&rows[j].2, v);
        }
        if !factor.is_zero() {
            dual.push((*i, factor));
        }
    }
    dual
}

// Process the largest violations first. The live directions span the common
// kernel of processed rows. Each removed pivot is normalized against its row
// and vanishes on all earlier rows, giving a triangular lower-bound witness.
fn choose(rows: &[Row], m: usize) -> Result<Choice> {
    let mut live: Vec<Vec<F>> = (0..m)
        .map(|i| {
            let mut e = vec![F::zero(); m];
            e[i] = F::one();
            e
        })
        .collect();
    let mut pivots = Vec::new();
    for (index, (slack, _, row)) in rows.iter().enumerate() {
        if *slack == 0 {
            break;
        }
        let Some((pivot, value)) = live
            .iter()
            .enumerate()
            .map(|(j, v)| (j, dot(row, v)))
            .find(|(_, v)| !v.is_zero())
        else {
            continue;
        };
        let mut removed = live.swap_remove(pivot);
        normalize(&mut removed, value);
        for v in &mut live {
            let factor = dot(row, v);
            if !factor.is_zero() {
                for (x, &y) in v.iter_mut().zip(&removed) {
                    *x -= factor * y;
                }
            }
        }
        if live.iter().all(|v| sum(v).is_zero()) {
            // A unit-sum vector existed just before this step.
            let mass = sum(&removed);
            ensure!(!mass.is_zero(), "affine pivot lost normalization");
            pivots.push((index, removed.clone()));
            normalize(&mut removed, mass);
            return Ok(Choice {
                lambda: removed,
                dual: back_substitute(rows, &pivots),
                uniform_slack: *slack,
            });
        }
        pivots.push((index, removed));
    }
    let mut v = live
        .into_iter()
        .find(|v| !sum(v).is_zero())
        .ok_or_else(|| eyre!("missing affine direction"))?;
    let mass = sum(&v);
    normalize(&mut v, mass);
    Ok(Choice {
        lambda: v,
        dual: Vec::new(),
        uniform_slack: 0,
    })
}

pub(super) fn solve(
    labels: Labels,
    m: usize,
    gens: &[(Polynomial, Vec<u64>)],
    profiles: &[Profile],
) -> Result<Optimum> {
    let mut rows: Vec<_> = labels
        .into_iter()
        .map(|(label, row)| {
            let excess = profiles
                .iter()
                .enumerate()
                .map(|(j, p)| cost(&label, gens, p, j).saturating_sub(p.budget))
                .max()
                .unwrap_or(0);
            (excess, label, row)
        })
        .collect();
    rows.sort_by_key(|r| std::cmp::Reverse(r.0));
    let Choice {
        lambda,
        dual,
        uniform_slack,
    } = choose(&rows, m)?;
    // Recheck both bounds from the original rows, not the eliminated matrix.
    ensure!(sum(&lambda) == F::one(), "affine sum mismatch");
    let mut costs = vec![0; profiles.len()];
    for (_, label, row) in &rows {
        if !dot(row, &lambda).is_zero() {
            for (j, p) in profiles.iter().enumerate() {
                costs[j] = costs[j].max(cost(label, gens, p, j));
            }
        }
    }
    ensure!(
        costs
            .iter()
            .zip(profiles)
            .all(|(&v, p)| v.saturating_sub(p.budget) <= uniform_slack),
        "affine upper bound mismatch"
    );
    let mut lower_bound = Vec::new();
    let mut total = vec![F::zero(); m];
    for (i, factor) in dual {
        let (delta, (generator, powers), row) = &rows[i];
        ensure!(*delta >= uniform_slack, "underpriced dual row");
        for &(j, x) in row {
            total[j] += x * factor;
        }
        lower_bound.push(Contributor {
            generator: *generator,
            powers: powers.clone(),
            factor: to_biguint(factor).to_string(),
        });
    }
    ensure!(
        uniform_slack == 0 || total.iter().all(|x| *x == F::one()),
        "affine lower bound mismatch"
    );
    Ok(Optimum {
        uniform_slack,
        coefficients: lambda
            .into_iter()
            .map(|x| to_biguint(x).to_string())
            .collect(),
        costs,
        lower_bound,
    })
}
