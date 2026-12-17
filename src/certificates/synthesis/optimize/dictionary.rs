//! Enumerate the finite degree slice once for all targets in a chain.
use super::{Budget, Powers, Problem, Profile};
use crate::certificates::finite::minimum_cover;
use color_eyre::eyre::{Result, ensure};

pub(super) struct Column {
    pub row: usize,
    pub shift: Powers,
    pub degree: usize,
    pub price: u64,
    violations: usize,
}

fn weight(m: &[u16], p: &Profile) -> u64 {
    m.iter()
        .zip(&p.weights)
        .map(|(&a, &b)| u64::from(a) * u64::from(b))
        .sum()
}

pub(super) fn build(
    problem: &Problem,
    index: usize,
    budget: &mut Budget,
) -> Result<(Vec<Column>, Vec<usize>)> {
    let ps = &problem.statement.profiles;
    ensure!(
        ps.len() <= 17 && index < ps.len(),
        "expected 0..16 extra profiles and a valid cost index"
    );
    let mut cols = Vec::new();
    let mut m = vec![0; problem.statement.witnesses.len()];
    for (g, row) in problem.generators.iter().enumerate() {
        let costs: Vec<_> = ps
            .iter()
            .map(|p| row.keys().map(|e| weight(e, p)).max().unwrap())
            .collect();
        for d in costs[0]..=ps[0].budget {
            super::super::monomials(0, (d - costs[0]) as usize, &mut m, &mut |shift| {
                budget.charge(ps.len() * shift.len())?;
                let mut violations = 0;
                for (i, p) in ps.iter().enumerate().skip(1) {
                    if costs[i] + weight(shift, p) > p.budget {
                        violations |= 1 << (i - 1);
                    }
                }
                cols.push(Column {
                    row: g,
                    shift: shift.to_vec(),
                    degree: d as usize,
                    price: costs[index] + weight(shift, &ps[index]),
                    violations,
                });
                Ok(())
            })?;
        }
    }
    // Preserve membership of every column, not just the answer on one goal.
    let cover = minimum_cover(
        ps.len() - 1,
        cols.iter().map(|c| c.violations).filter(|&v| v != 0),
    )?
    .unwrap();
    cols.retain(|c| c.violations & cover == 0);
    ensure!(
        cols.iter().all(|c| c.violations == 0),
        "incomplete profile cover"
    );
    cols.sort_by_key(|c| (c.price, c.degree, c.row));
    Ok((
        cols,
        (1..ps.len())
            .filter(|&i| cover & (1 << (i - 1)) != 0)
            .collect(),
    ))
}
