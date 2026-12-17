//! P13 §5: syntactic fixation of a finite collection of multilinear F₂ rows.
//! No input, output or auxiliary roles are inferred from coordinate numbers.

use serde_json::{Value, json};

#[cfg(test)]
mod tests;

fn validate(variables: u32, rows: &mut [Vec<u64>]) -> Result<(), String> {
    if !(1..=12).contains(&variables) {
        return Err("leaf: variables must be in 1..=12".into());
    }
    if !(1..=128).contains(&rows.len()) {
        return Err("leaf: row count must be in 1..=128".into());
    }
    let mut seen = std::collections::BTreeSet::new();
    for (i, row) in rows.iter_mut().enumerate() {
        if !(1..=3).contains(&row.len()) {
            return Err(format!("leaf: row {i}: monomial count must be in 1..=3"));
        }
        let mut support = 0;
        for &term in row.iter() {
            if term >= 1 << variables {
                return Err(format!("leaf: row {i}: mask {term} outside alphabet"));
            }
            if term.count_ones() > 2 {
                return Err(format!("leaf: row {i}: degree exceeds 2"));
            }
            support |= term;
        }
        if support.count_ones() > 3 {
            return Err(format!("leaf: row {i}: arity exceeds 3"));
        }
        row.sort_unstable();
        if row.windows(2).any(|pair| pair[0] == pair[1]) {
            return Err(format!("leaf: row {i}: duplicate monomial"));
        }
        if !seen.insert(row.as_slice()) {
            return Err(format!("leaf: duplicate row {i}"));
        }
    }
    Ok(())
}

// Replay by direct substitution, not by testing any pairwise differences.
fn remaining_terms(row: &[u64], fixed: u64, ones: u64) -> usize {
    let mut terms = [0; 3];
    let mut len = 0;
    for &term in row {
        if term & fixed & !ones != 0 {
            continue;
        }
        let residual = term & !fixed;
        if let Some(i) = terms[..len].iter().position(|&m| m == residual) {
            len -= 1;
            terms[i] = terms[len];
        } else {
            terms[len] = residual;
            len += 1;
        }
    }
    len
}

#[derive(Default)]
struct Replay {
    assignments: usize,
    max_terms: usize,
    smaller: usize,
}

fn replay(variables: u32, rows: &[Vec<u64>], mask: u64) -> Result<Replay, String> {
    let mut checked = Replay::default();
    let mut ones = mask;
    loop {
        for row in rows {
            let count = remaining_terms(row, mask, ones);
            if count > 2 {
                return Err("leaf: proposed fixation failed substitution".into());
            }
            checked.max_terms = checked.max_terms.max(count);
        }
        checked.assignments += 1;
        if ones == 0 {
            break;
        }
        ones = (ones - 1) & mask;
    }
    // Every smaller set must fail on an actual assignment: use all ones.
    for smaller in 0..1u64 << variables {
        if smaller.count_ones() < mask.count_ones() {
            if !rows
                .iter()
                .any(|row| remaining_terms(row, smaller, smaller) > 2)
            {
                return Err("leaf: proposed fixation not minimal".into());
            }
            checked.smaller += 1;
        }
    }
    Ok(checked)
}

pub(crate) fn evaluate(variables: u32, mut rows: Vec<Vec<u64>>) -> Result<Value, String> {
    validate(variables, &mut rows)?;
    // At all ones no term vanishes: two projections must coincide.
    // Equivalently the fixed set contains their entire symmetric difference.
    // Other assignments can only kill terms or preserve the collision.
    let differences: Vec<_> = rows
        .iter()
        .filter_map(|row| match row.as_slice() {
            [a, b, c] => Some([a ^ b, a ^ c, b ^ c]),
            _ => None,
        })
        .collect();
    let mask = (0..1u64 << variables)
        .filter(|&fixed| {
            differences
                .iter()
                .all(|pairs| pairs.iter().any(|&d| d & !fixed == 0))
        })
        .min_by_key(|m| (m.count_ones(), *m))
        .ok_or("leaf: no fixation found")?;
    let coordinates: Vec<_> = (0..variables).filter(|&i| mask & (1 << i) != 0).collect();
    let checked = replay(variables, &rows, mask)?;
    Ok(json!({
        "scope": "f2_multilinear_fixation_only",
        "variables": variables,
        "row_count": rows.len(),
        "k": differences.len(),
        "t": mask.count_ones(),
        "mask": mask,
        "coordinates": coordinates,
        "assignments_checked": checked.assignments,
        "max_remaining_terms": checked.max_terms,
        "smaller_subsets_rejected": checked.smaller,
    }))
}
