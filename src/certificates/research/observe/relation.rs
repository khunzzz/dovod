//! A linear observable is constant on a fibre iff it kills all differences
//! from any one anchor in that fibre. Empty fibres impose no conditions.
use super::prime;
use color_eyre::eyre::{Result, ensure};
use serde_json::{Value, json};

fn subtract(row: &mut [usize], basis: &[usize], scale: usize, p: usize) {
    for (a, b) in row.iter_mut().zip(basis) {
        *a = (*a + p * p - scale * b) % p;
    }
}

pub(super) fn linear(p: usize, width: usize, layers: &[Vec<Vec<usize>>]) -> Result<Value> {
    prime(p)?;
    ensure!(
        (1..=32).contains(&width) && (1..=256).contains(&layers.len()),
        "invalid relation size"
    );
    let mut pivots: Vec<Option<Vec<usize>>> = vec![None; width];
    for layer in layers {
        let Some(anchor) = layer.first() else {
            continue;
        };
        ensure!(
            layer
                .iter()
                .all(|v| v.len() == width && v.iter().all(|&c| c < p)),
            "expected rows of canonical residues"
        );
        for point in &layer[1..] {
            let mut row = point.clone();
            subtract(&mut row, anchor, 1, p);
            for (i, pivot) in pivots.iter().enumerate() {
                if let Some(v) = pivot {
                    let scale = row[i];
                    subtract(&mut row, v, scale, p);
                }
            }
            let Some(col) = row.iter().position(|&x| x != 0) else {
                continue;
            };
            let inverse = (1..p).find(|i| i * row[col] % p == 1).unwrap();
            for x in &mut row {
                *x = *x * inverse % p;
            }
            for pivot in pivots.iter_mut().flatten() {
                let scale = pivot[col];
                subtract(pivot, &row, scale, p);
            }
            pivots[col] = Some(row);
        }
    }
    let basis: Vec<Vec<_>> = (0..width)
        .filter(|&i| pivots[i].is_none())
        .map(|free| {
            pivots
                .iter()
                .enumerate()
                .map(|(i, row)| {
                    row.as_ref()
                        .map_or(usize::from(i == free), |r| (p - r[free]) % p)
                })
                .collect()
        })
        .collect();
    Ok(json!({"basis":basis,"partial":layers.iter().any(Vec::is_empty)}))
}
