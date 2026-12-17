//! T008 C3 for rows after the affine stage (no affine input equations).
use super::{
    algebra::{Basis, bits, shift},
    leaf::Leaf,
};
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    separator: usize,
    private: usize,
    rows: Vec<Vec<usize>>,
}

fn affine(points: u128) -> bool {
    let origin = points.trailing_zeros() as usize;
    bits(points).all(|x| bits(points).all(|y| points & (1u128 << (origin ^ x ^ y)) != 0))
}

// Coordinates (alpha, s) in private ANF and separator values. Ambient
// monomials restrict onto every affine plane without lowering the row charge.
fn restrict(p: u128, s: usize, plane: u128) -> u128 {
    let mut out = 0u128;
    for m in bits(p) {
        let v = m % (1 << s);
        for x in bits(plane) {
            if x & v == v {
                out ^= 1u128 << (m - v + x);
            }
        }
    }
    out
}

fn layer(rows: &[u128], s: usize, y: usize, plane: u128, d: u32) -> Vec<u128> {
    let mut span = Basis::new();
    for &p in rows {
        let cost = bits(p).map(usize::count_ones).max().unwrap_or(0);
        if cost > d {
            continue;
        }
        span.insert(restrict(p, s, plane));
        if cost < d {
            for i in 0..s + y {
                span.insert(restrict(shift(p, 1 << i), s, plane));
            }
        }
    }
    // Keep dependencies that cancel every nonlinear private coefficient.
    let allowed = (1u128 << ((1 + y) << s)) - 1;
    span.intersection(allowed).collect()
}

fn combine(rows: &[u128], mask: usize) -> u128 {
    bits(mask as u128).fold(0, |v, i| v ^ rows[i])
}

impl Input {
    pub fn evaluate(self) -> Result<Value> {
        let (s, y) = (self.separator, self.private);
        ensure!(
            s <= 4 && (1..=2).contains(&y),
            "cubic: separator<=4, private=1..2"
        );
        let rows = Leaf {
            separator: s,
            weights: vec![vec![1]; s + y],
            loss: vec![0],
            rows: self.rows,
        }
        .validate(&[])?;
        ensure!(
            rows.iter().all(|&p| bits(p).any(|m| m.count_ones() >= 2)),
            "cubic requires non-affine rows; use block for affine inputs"
        );
        let full = (1u128 << (1 << s)) - 1;
        let mut planes = 0;
        let mut work = 0usize;
        for plane in (1..=full)
            .rev()
            .filter(|&p| p.count_ones().is_power_of_two() && affine(p))
        {
            planes += 1;
            let small = layer(&rows, s, y, plane, 2);
            let large = layer(&rows, s, y, plane, 3);
            let n = s + small.len();
            ensure!(
                n <= 7 && large.len() <= 10,
                "cubic: too many auxiliary variables or cubic directions"
            );
            work += 1usize << (n + large.len());
            ensure!(work <= 1_048_576, "cubic work limit");
            for h in 0..1 << large.len() {
                let base = combine(&large, h);
                let mut domain = 0u128;
                let mut target = 0u128;
                let mut coeff = vec![0u128; y];
                for u in 0..1 << small.len() {
                    let pair = base ^ combine(&small, u);
                    domain |= plane << (u << s);
                    target |= (pair & plane) << (u << s);
                    for (i, v) in coeff.iter_mut().enumerate() {
                        *v |= ((pair >> ((1 << i) << s)) & plane) << (u << s);
                    }
                }
                let zeros = coeff.iter().fold(domain, |z, v| z & !v);
                if zeros == 0 {
                    continue;
                }
                let mut span = Basis::new();
                for v in coeff {
                    span.insert(v);
                    for i in 0..n {
                        let mask = bits(v)
                            .filter(|&x| x & (1 << i) != 0)
                            .fold(0, |w, x| w | (1u128 << x));
                        span.insert(mask);
                    }
                }
                if !span.contains(target) {
                    return Ok(json!({
                        "mode": "cubic",
                        "transfer": false,
                        "full_space_passes": plane!=full,
                        "planes_tested": planes,
                        "failure": {"plane": bits(plane).collect::<Vec<_>>(),
                        "zero": zeros.trailing_zeros(),
                        "h3_mask": h,
                        "parameters": small.len(),
                        "rank": span.rank()}
                    }));
                }
            }
        }
        Ok(json!({
            "mode": "cubic",
            "transfer": true,
            "full_space_passes": true,
            "planes_tested": planes,
            "failure": null
        }))
    }
}
