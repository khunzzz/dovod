//! Bounded constructive search in the formal polynomial ring over BN254.
//! No field equations or reductions modulo a Boolean grid are implicit.
mod basis;
pub(in crate::certificates) mod composition;
pub(super) mod optimize;
mod profiles;

use super::{
    polynomial::{Poly, Powers, add, encode, input_only, product},
    statement::Problem,
};
use crate::weighted::schema::Certificate;
use basis::Basis;
use color_eyre::eyre::{Result, bail, ensure};
use profiles::Filter;

// These are whole-request limits, not per-step promises. The replay kernel has
// its own, independent product and output limits.
const MAX_CANDIDATES: usize = 16_384;
const MAX_WORK: usize = 2_000_000;
#[derive(Default)]
struct Budget {
    candidates: usize,
    work: usize,
}
impl Budget {
    fn charge(&mut self, count: usize) -> Result<()> {
        self.work += count;
        ensure!(self.work <= MAX_WORK, "synthesis work limit exceeded");
        Ok(())
    }
}

/// Enumerate exponent vectors of exactly this total degree, without building
/// the Cartesian power or any dense transition matrix. Depth is bounded by 4.
fn monomials(
    start: usize,
    degree: usize,
    powers: &mut [u16],
    visit: &mut impl FnMut(&[u16]) -> Result<()>,
) -> Result<()> {
    if degree == 0 {
        return visit(powers);
    }
    for i in start..powers.len() {
        powers[i] += 1;
        monomials(i, degree - 1, powers, visit)?;
        powers[i] -= 1;
    }
    Ok(())
}

pub(super) fn prove(problem: &Problem) -> Result<Vec<Certificate>> {
    let mut budget = Budget::default();
    let filter = Filter::new(&problem.statement.profiles, &problem.generators);
    (0..=problem.statement.via.len())
        .map(|i| step(problem, &filter, i, &mut budget))
        .collect()
}

fn step(
    problem: &Problem,
    filter: &Filter<'_>,
    i: usize,
    budget: &mut Budget,
) -> Result<Certificate> {
    let s = &problem.statement;
    let prefix = s.inputs + i;
    let mut basis = Basis::default();
    let mut sources: Vec<(usize, Powers)> = Vec::new();
    let mut target = problem.target(i);
    target.retain(|p, _| !input_only(p, prefix));
    let mut powers = vec![0; s.witnesses.len()];
    for degree in 0..=s.profiles[0].budget as usize {
        for (g, row) in problem.generators.iter().enumerate() {
            let Some(extra) = degree.checked_sub(filter.degree(g)) else {
                continue;
            };
            monomials(0, extra, &mut powers, &mut |m| {
                budget.candidates += 1;
                ensure!(
                    budget.candidates <= MAX_CANDIDATES,
                    "synthesis candidate limit exceeded"
                );
                if !filter.permits(g, m) {
                    return Ok(());
                }
                budget.charge(row.len())?;
                let mut projected = Poly::new();
                for (a, &k) in row {
                    let key = product(m, a);
                    if !input_only(&key, prefix) {
                        projected.insert(key, k);
                    }
                }
                if !projected.is_empty() && basis.insert(projected, sources.len(), budget)? {
                    sources.push((g, m.to_vec()));
                }
                Ok(())
            })?;
        }
        if let Some(solution) = basis.solve(target.clone(), budget)? {
            let mut factors = vec![Poly::new(); problem.generators.len()];
            for (slot, k) in solution {
                let (g, m) = &sources[slot];
                add(&mut factors[*g], m.clone(), k);
            }
            return recover(problem, i, factors);
        }
    }
    bail!("no certificate in the requested search space for step {i}")
}

/// Derive h by replaying the original products, including the columns omitted
/// by the search. A multiplicative shift must happen *before* projection.
pub(super) fn recover(problem: &Problem, step: usize, factors: Vec<Poly>) -> Result<Certificate> {
    let mut residual = problem.target(step);
    let mut remaining = 65_536;
    for (row, factor) in problem.generators.iter().zip(&factors) {
        ensure!(
            factor.len() <= remaining / row.len(),
            "too many proof products"
        );
        remaining -= factor.len() * row.len();
        for (m, &k) in factor {
            for (p, &v) in row {
                add(&mut residual, product(m, p), -(k * v));
            }
        }
    }
    ensure!(
        residual
            .keys()
            .all(|m| input_only(m, problem.statement.inputs + step)),
        "residual is not a function of certified inputs"
    );
    Ok(Certificate {
        h: encode(&residual),
        multipliers: factors.iter().map(encode).collect(),
    })
}
