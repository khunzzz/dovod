//! T004–006: finite dictionary, fixed rays. Records are abstract vectors
//! and charged supports, not assertions that a polynomial identity is valid.
use super::prime::Span;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeMap;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Record {
    query: Vec<u16>,
    products: Vec<Vec<u16>>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Dictionary {
    prime: u16,
    weights: Vec<Vec<u32>>,
    records: Vec<Record>,
}

impl Record {
    fn costs(&self, weights: &[Vec<u32>]) -> Vec<u64> {
        weights
            .iter()
            .map(|w| {
                self.products
                    .iter()
                    .map(|m| {
                        m.iter()
                            .zip(w)
                            .map(|(&x, &a)| u64::from(x) * u64::from(a))
                            .sum()
                    })
                    .max()
                    .unwrap_or(0)
            })
            .collect()
    }
}

fn within(cost: &[u64], cap: &[u64]) -> bool {
    cost.iter().zip(cap).all(|(x, y)| x <= y)
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    let Dictionary {
        prime,
        weights,
        records,
    } = serde_json::from_slice(bytes)?;
    ensure!(
        matches!(prime, 2 | 3 | 5 | 7)
            && (1..=128).contains(&records.len())
            && (1..=32).contains(&weights.len()),
        "invalid field or dictionary size"
    );
    let n = weights[0].len();
    let k = records[0].query.len();
    ensure!(
        (1..=32).contains(&n) && (1..=32).contains(&k) && weights.iter().all(|w| w.len() == n),
        "invalid dimensions"
    );
    let mut groups = BTreeMap::<Vec<u64>, Vec<usize>>::new();
    let mut costs = Vec::new();
    for (i, r) in records.iter().enumerate() {
        ensure!(
            r.query.len() == k
                && r.query.iter().all(|&x| x < prime)
                && r.products.iter().all(|m| m.len() == n),
            "invalid query or support"
        );
        let cost = r.costs(&weights);
        groups.entry(cost.clone()).or_default().push(i);
        costs.push(cost);
    }
    let mut indices = Vec::<usize>::new();
    let mut levels = Vec::new();
    // Lexicographic order extends coordinatewise order. At a new cost vector
    // the rank increment modulo all strict predecessors is unavoidable.
    // Those increments suffice by induction for every lower orthant.
    for (cap, group) in groups {
        let mut span = Span::new(prime, k);
        for &j in &indices {
            if within(&costs[j], &cap) {
                span.insert(records[j].query.clone());
            }
        }
        let before = span.rank();
        for j in group {
            if span.insert(records[j].query.clone()) {
                indices.push(j);
            }
        }
        let after = span.rank();
        for (j, r) in records.iter().enumerate() {
            if within(&costs[j], &cap) {
                ensure!(!span.insert(r.query.clone()), "incomplete dictionary");
            }
        }
        levels.push(json!({"budget":cap,"before":before,"after":after}));
    }
    indices.sort_unstable();
    Ok(json!({"indices":indices,"costs":costs,"levels":levels}))
}
