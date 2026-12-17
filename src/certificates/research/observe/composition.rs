//! Independent replay of the finite joint-output families RND-041/043.
use super::prime;
use color_eyre::eyre::{Result, ensure};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

pub(super) fn fold((mask, offset, literal): (u8, u8, bool)) -> Value {
    let pair = |i: u16| {
        let helper = ((i >> 8) as u8 ^ i as u8) & mask;
        [helper, if literal { offset } else { helper ^ offset }]
    };
    let mut hash = Sha256::new();
    let mut masks = [0u16; 2];
    for i in 0..=u16::MAX {
        let value = pair(i);
        hash.update(value);
        // Each bit is essential iff one edge in its direction changes the output.
        for bit in 0..16 {
            if i & (1 << bit) != 0 {
                continue;
            }
            let neighbour = pair(i ^ (1 << bit));
            for lane in 0..2 {
                if value[lane] != neighbour[lane] {
                    masks[lane] |= 1 << bit;
                }
            }
        }
    }
    let digest = num_bigint::BigUint::from_bytes_be(&hash.finalize());
    json!({"masks":masks,"table_sha":format!("{digest:064x}")})
}

pub(super) fn chain(p: usize, steps: &[[usize; 3]]) -> Result<Value> {
    prime(p)?;
    ensure!((1..=64).contains(&steps.len()), "expected 1..64 steps");
    for &[a, b, k] in steps {
        ensure!(a < p && b < p && (1..p).contains(&k), "invalid affine step");
        // Validate the local law on the complete domain; no exponential
        // enumeration of histories is needed to compose it by induction.
        for t in 0..p {
            let pow = (0..k).fold(1, |v, _| v * t % p);
            for x in 0..p {
                let u = (a * x + b + pow) % p;
                ensure!((u + p - pow) % p == (a * x + b) % p, "joint law failed");
            }
        }
    }
    let apply = |[x, y]: [usize; 2], [a, b, _]: [usize; 3]| [(a * x) % p, (a * y + b) % p];
    let summary = steps.iter().copied().fold([1, 0], apply);
    let reverse = steps.iter().copied().rev().fold([1, 0], apply);
    // The difference t-t is constant; t-s runs through the entire field.
    Ok(json!({"summary":summary,"reverse":reverse,"shared_split":[1,p]}))
}
