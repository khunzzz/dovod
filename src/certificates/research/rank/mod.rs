//! Bounded replay of the synthetic nine-profile F2 family in P14.
use super::binary as linear;
mod lower;
mod model;
#[cfg(test)]
mod tests;
mod transfer;
mod upper;

use model::Family;
use serde_json::{Value, json};

pub(crate) fn evaluate(n: u32) -> Result<serde_json::Value, String> {
    let f = Family::build(n)?;
    check(&f)
}

fn check(f: &Family) -> Result<Value, String> {
    f.validate()?;
    let (grid, transfer, r_a) = transfer::check(f)?;
    let (upper, rho) = upper::check(f)?;
    let lower = lower::check(f)?;
    if r_a <= rho {
        return Err("no rank gap".into());
    }
    Ok(json!({
        "scope": "P14 synthetic F2, bounded instance; P07 paid-layer and P11 immobility checks; not a universal proof",
        "n_range": [1, 2],
        "n": f.h.len(),
        "profiles": f.budget.len(),
        "weight_denominator": f.d,
        "dimension": f.p.len(),
        "selectors": f.s.len(),
        "rho": rho,
        "r_a": r_a,
        "gap": r_a-rho,
        "grid": grid,
        "transfer": transfer,
        "upper": upper,
        "lower": lower,
    }))
}
