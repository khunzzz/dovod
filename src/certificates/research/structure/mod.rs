//! Bounded structural controls. Each input names exactly one mathematical model.
mod block;
mod cuts;
use color_eyre::eyre::{Result, ensure};
use num_bigint::BigUint;
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Request {
    Tent {
        prime: u32,
        width: u32,
        slope: u32,
    },
    Block {
        prime: u16,
        variables: usize,
        patterns: Vec<[usize; 2]>,
    },
    Cuts {
        labels: Vec<Vec<u16>>,
        target: Vec<Vec<u16>>,
    },
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    match serde_json::from_slice(bytes)? {
        Request::Cuts { labels, target } => cuts::evaluate(&labels, &target),
        Request::Block {
            prime,
            variables,
            patterns,
        } => block::evaluate(prime, variables, &patterns),
        Request::Tent {
            prime,
            width,
            slope,
        } => tent(prime, width, slope),
    }
}

// T019-spine / T022-relay, midpoint, including paid field equations.
// Necessary conditions only, not a construction with this many variables.
fn tent(q: u32, r: u32, slope: u32) -> Result<Value> {
    ensure!(
        (2..=127).contains(&q) && (2..q).all(|i| !q.is_multiple_of(i)),
        "expected small prime"
    );
    ensure!(
        (6..=65_535).contains(&r) && (1..=65_535).contains(&slope),
        "invalid width or slope"
    );
    let direct = slope.div_ceil(2 * (q - 1));
    let levels = direct.saturating_sub(2).div_ceil(r + 1).saturating_sub(1);
    // ceil(log2(n/(r+1))) >= levels iff n > (r+1) 2^(levels-1) for levels>0.
    let separated = if levels == 0 {
        BigUint::from(0u32)
    } else {
        (BigUint::from(r + 1) << (levels - 1)) + 1u32
    };
    let lower = separated.max(BigUint::from(direct.max(2)));
    Ok(
        json!({"lower_bound":lower.to_string(),"levels":levels,"direct":direct,"paid_field_equations":true}),
    )
}
