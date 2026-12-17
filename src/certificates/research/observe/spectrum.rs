//! RND-044/045: reduced degree on a full grid, NOT formal product cost.
use super::prime;
use color_eyre::eyre::{Result, ensure};
use serde_json::{Value, json};

// The Newton coefficient of order r is Delta^r g(0)/r!. Here r<p.
// Use None for the zero function; degree zero is reserved for constants.
fn degree(p: usize, values: &[usize]) -> Option<usize> {
    let mut diffs = values.to_vec();
    let mut d = None;
    for r in 0..p {
        if diffs[0] != 0 {
            d = Some(r);
        }
        for i in 0..p - r - 1 {
            diffs[i] = (p + diffs[i + 1] - diffs[i]) % p;
        }
    }
    d
}

pub(super) fn shear(p: usize, g: &[usize]) -> Result<Value> {
    prime(p)?;
    ensure!(
        g.len() == p && g.iter().all(|&x| x < p),
        "expected one residue per field element"
    );
    let mut values = vec![1; p];
    let mut height = 0;
    let mut winner = 0;
    let mut certificate = Vec::new();
    let mut degrees = Vec::new();
    for j in 0..p {
        if j > 0 {
            for (v, x) in values.iter_mut().zip(g) {
                *v = *v * x % p;
            }
            height += 1;
            if let Some(e) = degree(p, &values)
                && e > height
            {
                winner = j;
                height = e;
            }
        }
        degrees.push(height);
        certificate.push([j, winner, height]);
    }
    let dimensions: Vec<_> = (0..=2 * p - 2)
        .map(|d| degrees.partition_point(|&h| h <= d))
        .collect();
    Ok(json!({"degrees":degrees,"dimensions":dimensions,"certificate":certificate}))
}

pub(super) fn power(p: usize, k: usize, claimed: Option<Vec<[usize; 3]>>) -> Result<Value> {
    prime(p)?;
    ensure!((1..p).contains(&k), "exponent outside 1..p");
    let values: Vec<_> = (0..p).map(|x| (0..k).fold(1, |a, _| a * x % p)).collect();
    let report = shear(p, &values)?;
    // Independent check by direct expansion. Binomial coefficients do not
    // vanish for j<p. On ties the smallest i must win.
    let mut expected = Vec::new();
    for j in 0..p {
        let mut row = [j, 0, j];
        for i in 1..=j {
            let d = j - i + 1 + (k * i - 1) % (p - 1);
            if d > row[2] {
                row = [j, i, d];
            }
        }
        expected.push(row);
    }
    ensure!(
        report["certificate"] == json!(expected),
        "independent degree mismatch"
    );
    if let Some(rows) = claimed {
        ensure!(rows == expected, "invalid degree certificate");
    }
    Ok(report)
}
