//! Fixed-core version of the comparison in S01. One bit per square-free
//! monomial, indexed by its variable mask. The low prefix is the visible ring.
use super::binary::Basis;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeSet;

type Space = Basis<8>;
type Rows = Vec<Vec<u16>>;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    variables: u8,
    visible: u8,
    budget: u8,
    core: Rows,
    left: Rows,
    right: Rows,
}

fn validate(rows: &Rows, width: u8) -> Result<()> {
    ensure!(rows.len() <= 128, "at most 128 rows per list");
    for row in rows {
        ensure!(
            !row.is_empty() && row.len() <= 64,
            "expected 1..64 terms in each row"
        );
        let mut seen = BTreeSet::new();
        ensure!(
            row.iter().all(|&m| m < (1 << width) && seen.insert(m)),
            "invalid or repeated monomial mask"
        );
    }
    Ok(())
}

impl Request {
    fn external(&self, leaf: &Rows) -> Space {
        let mut space = Space::new();
        for row in self.core.iter().chain(leaf) {
            let degree = row.iter().map(|m| m.count_ones()).max().unwrap_or_default();
            // Charge before cancellation/reduction; Boolean axis rows are paid.
            // Square-free shifts suffice since reducing a multiplier never
            // increases its cost. X^2 -> X lifts at the pre-reduction degree.
            for shift in 0..1u16 << self.variables {
                if degree + shift.count_ones() > u32::from(self.budget) {
                    continue;
                }
                let mut column = [0u32; 8];
                for &term in row {
                    let j = usize::from(term | shift);
                    column[j / 32] ^= 1 << (j % 32);
                }
                space.insert(column);
            }
        }
        space.intersect_prefix(1 << self.visible)
    }
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    let r: Request = serde_json::from_slice(bytes)?;
    ensure!(
        (1..=8).contains(&r.variables) && (1..=r.variables).contains(&r.visible),
        "expected 1 <= visible <= variables <= 8"
    );
    validate(&r.core, r.visible)?;
    validate(&r.left, r.variables)?;
    validate(&r.right, r.variables)?;
    let left = r.external(&r.left);
    let right = r.external(&r.right);
    let relation = match (left.is_subspace_of(&right), right.is_subspace_of(&left)) {
        (true, true) => "equal",
        (true, false) => "left_strict_subset",
        (false, true) => "right_strict_subset",
        (false, false) => "incomparable",
    };
    Ok(json!({
        "schema":"dovod-projection-f2-v1", "scope":"one_core_one_budget",
        "budget":r.budget, "visible":r.visible, "variables":r.variables,
        "left_dimension":left.rank(), "right_dimension":right.rank(), "relation":relation,
    }))
}
