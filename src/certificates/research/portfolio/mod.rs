//! W+, T002, T003. A column is one fixed record, not a separate choice
//! of coefficients at every weight. Row numbers in the report are profiles.
mod formal;
use super::super::finite::minimum_cover;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Input {
    Formal(formal::Input),
    Copies {
        weights: Vec<Vec<u32>>,
    },
    Ternary {
        weights: Vec<Vec<u32>>,
    },
    Polynomial {
        weights: Vec<Vec<u32>>,
    },
    Output {
        weights: Vec<Vec<u32>>,
        prime: Option<u32>,
    },
}

fn indices(mask: usize) -> Vec<usize> {
    (0..16).filter(|i| mask & (1 << i) != 0).collect()
}

fn portfolio(costs: Vec<Vec<u64>>, scope: &str) -> Result<Value> {
    let n = costs[0].len();
    ensure!((1..=16).contains(&n), "expected 1..16 records");
    let minima: Vec<_> = costs.iter().map(|row| *row.iter().min().unwrap()).collect();
    let winners: Vec<_> = costs
        .iter()
        .zip(&minima)
        .map(|(row, m)| {
            row.iter()
                .enumerate()
                .fold(0usize, |mask, (i, v)| mask | (usize::from(v == m) << i))
        })
        .collect();
    let cover = minimum_cover(n, winners.iter().copied())?.unwrap();
    let losses = (0..n).map(|i| {
        winners.iter().enumerate().fold(0usize, |acc, (j, v)| {
            acc | (usize::from(v & (1 << i) == 0) << j)
        })
    });
    let conflict = minimum_cover(winners.len(), losses)?.map(indices);
    let joint = indices(winners.iter().fold(usize::MAX, |a, b| a & b));
    Ok(
        json!({"scope":scope,"costs":costs,"minima":minima,"cover":indices(cover),"joint":joint,"minimum_conflict":conflict}),
    )
}

fn profiles(rows: Vec<Vec<u32>>) -> Result<Vec<Vec<u64>>> {
    ensure!((1..=16).contains(&rows.len()), "expected 1..16 profiles");
    let width = rows[0].len();
    ensure!(
        (2..=32).contains(&width) && rows.iter().all(|r| r.len() == width && !r.contains(&0)),
        "positive weights of equal width required"
    );
    Ok(rows
        .into_iter()
        .map(|row| row.into_iter().map(u64::from).collect())
        .collect())
}

// W+ §4. The price of a cyclic telescoping expansion is the highest cost
// of any intermediate product, including the two endpoints.
fn copies(row: &[u64]) -> Result<Vec<u64>> {
    ensure!(row.len().is_multiple_of(2), "expected paired weights");
    let n = row.len() / 2;
    let (v, u) = row.split_at(n);
    let start = v.iter().sum::<u64>();
    let mut costs = Vec::new();
    for offset in 0..n {
        let mut cur = start;
        let mut peak = cur;
        for j in 0..n {
            let i = (j + offset) % n;
            cur = cur - v[i] + u[i];
            peak = peak.max(cur);
        }
        costs.push(peak);
    }
    ensure!(
        costs.iter().min() == Some(&start.max(u.iter().sum())),
        "endpoint check failed"
    );
    Ok(costs)
}

fn quadratic(rows: Vec<Vec<u64>>, output: bool, prime: Option<u32>) -> Result<Value> {
    let end = rows[0].len() - usize::from(output);
    ensure!(
        (4..=19).contains(&end),
        "expected s,k,y, at least one auxiliary, and Y only for output"
    );
    // The same dominance theorem must cover the entire weight list, not
    // merely each profile separately. Never mix cones by taking their union.
    let mut extra = None;
    if let Some(q) = prime {
        ensure!(
            (2..=257).contains(&q) && (2..q).all(|i| !q.is_multiple_of(i)),
            "expected prime <=257"
        );
        if rows.iter().all(|w| w[0] <= w[end] && w[end] <= w[2]) {
            extra = Some(u64::from(q - 1));
        } else {
            ensure!(
                rows.iter().all(|w| w[1] <= w[end]),
                "no shared dominance domain"
            );
        }
    }
    let costs = rows
        .iter()
        .map(|w| {
            let (a, r, c) = (w[0], w[1], w[2]);
            let v = &w[3..end];
            let mut base = (r + c).max(a + v.iter().max().unwrap());
            if output {
                base = base.max(w[end]);
            }
            let mut charges: Vec<_> = v.iter().map(|t| base.max(r + a + t)).collect();
            if let Some(f) = extra {
                charges.push(base + f * (a + c));
            }
            charges
        })
        .collect();
    portfolio(costs, "dominant_records")
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    match serde_json::from_slice(bytes)? {
        Input::Formal(q) => q.solve(),
        Input::Copies { weights } => portfolio(
            profiles(weights)?
                .iter()
                .map(|r| copies(r))
                .collect::<Result<_>>()?,
            "cyclic_records",
        ),
        Input::Ternary { weights } => {
            let costs = profiles(weights)?
                .iter()
                .map(|r| {
                    let (&u, v) = r.split_last().unwrap();
                    v.iter().map(|w| u + 4 * w).collect()
                })
                .collect();
            portfolio(costs, "dominant_records")
        }
        Input::Polynomial { weights } => quadratic(profiles(weights)?, false, None),
        Input::Output { weights, prime } => quadratic(profiles(weights)?, true, prime),
    }
}
