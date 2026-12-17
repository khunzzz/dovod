//! Small exact optimization over the caller's fixed generators and lemma order.
//! No truncation: a work limit returns an error, never a provisional optimum.
mod dictionary;
mod width;

use super::{Budget, Poly, Powers, Problem, add, basis::Basis, input_only, product, recover};
use crate::{
    certificates::{Proof, SCHEMA, replay},
    weighted::{
        MAX_BYTES,
        schema::{Certificate, Profile},
    },
};
use color_eyre::eyre::{Result, ensure, eyre};
use dictionary::Column;
use serde::Serialize;

#[derive(Serialize)]
struct Step {
    cost: u64,
    degree: usize,
    opcodes: Vec<usize>,
    pathwidth: u32,
    order: Vec<u32>,
}

struct Query<'a> {
    problem: &'a Problem,
    step: usize,
    columns: &'a [Column],
}

impl Query<'_> {
    fn solve(
        &self,
        rows: usize,
        cost: u64,
        degree: usize,
        budget: &mut Budget,
    ) -> Result<Option<Certificate>> {
        let problem = self.problem;
        let prefix = problem.statement.inputs + self.step;
        let mut basis = Basis::default();
        budget.charge(self.columns.len() + 1)?;
        for (id, col) in self.columns.iter().enumerate() {
            if col.price > cost {
                break;
            }
            if col.degree > degree || rows & (1 << col.row) == 0 {
                continue;
            }
            let g = &problem.generators[col.row];
            budget.charge(g.len())?;
            let mut image = Poly::new();
            for (m, &k) in g {
                let key = product(m, &col.shift);
                if !input_only(&key, prefix) {
                    image.insert(key, k);
                }
            }
            if !image.is_empty() {
                basis.insert(image, id, budget)?;
            }
        }
        let mut target = problem.target(self.step);
        target.retain(|m, _| !input_only(m, prefix));
        let Some(solution) = basis.solve(target, budget)? else {
            return Ok(None);
        };
        let mut factors = vec![Poly::new(); problem.generators.len()];
        for (id, k) in solution {
            let col = &self.columns[id];
            add(&mut factors[col.row], col.shift.clone(), k);
        }
        recover(problem, self.step, factors).map(Some)
    }

    fn minimize(&self, budget: &mut Budget) -> Result<(Step, Certificate)> {
        let s = &self.problem.statement;
        let all = (1usize << s.opcodes.len()) - 1;
        let cap = s.profiles[0].budget as usize;
        let mut prices = vec![0];
        prices.extend(self.columns.iter().map(|c| c.price));
        prices.dedup();
        // Each feasibility predicate is monotone; only a column price can be a breakpoint.
        let (mut lo, mut hi) = (0, prices.len());
        while lo < hi {
            let mid = lo + (hi - lo) / 2;
            if self.solve(all, prices[mid], cap, budget)?.is_some() {
                hi = mid;
            } else {
                lo = mid + 1;
            }
        }
        let cost = *prices
            .get(lo)
            .ok_or_else(|| eyre!("no certificate for step {}", self.step))?;
        let mut degree = 0;
        while degree < cap && self.solve(all, cost, degree, budget)?.is_none() {
            degree += 1;
        }
        // At the first feasible cardinality every retained equation is necessary
        // for this subset; otherwise the smaller support would have won earlier.
        for size in 0..=s.opcodes.len() {
            let mut best: Option<(Step, Certificate)> = None;
            for mask in (0..=all).filter(|m| m.count_ones() as usize == size) {
                let Some(cert) = self.solve(mask, cost, degree, budget)? else {
                    continue;
                };
                let (pathwidth, order) = width::layout(self.problem, mask, budget)?;
                if best.as_ref().is_none_or(|(b, _)| b.pathwidth > pathwidth) {
                    let opcodes = s
                        .opcodes
                        .iter()
                        .enumerate()
                        .filter_map(|(i, &id)| (mask & (1 << i) != 0).then_some(id))
                        .collect();
                    best = Some((
                        Step {
                            cost,
                            degree,
                            opcodes,
                            pathwidth,
                            order,
                        },
                        cert,
                    ));
                }
            }
            if let Some(result) = best {
                return Ok(result);
            }
        }
        Err(eyre!("inconsistent support search"))
    }
}

pub(in crate::certificates) fn run(problem: &Problem, cost_index: usize) -> Result<String> {
    let s = &problem.statement;
    ensure!(
        s.witnesses.len() <= 12 && s.opcodes.len() <= 12,
        "exact optimization allows 12 variables and 12 nonzero rows"
    );
    let mut budget = Budget::default();
    let (columns, active_profiles) = dictionary::build(problem, cost_index, &mut budget)?;
    let mut steps = Vec::new();
    let mut proof = Proof {
        schema: SCHEMA.into(),
        statement: s.clone(),
        steps: vec![],
    };
    for step in 0..=s.via.len() {
        let (metrics, cert) = Query {
            problem,
            step,
            columns: &columns,
        }
        .minimize(&mut budget)?;
        steps.push(metrics);
        proof.steps.push(cert);
    }
    let receipt = replay::verify(problem, &proof)?;
    for (m, prices) in steps.iter().zip(&receipt.costs) {
        ensure!(
            m.cost == prices[cost_index] && m.degree as u64 == prices[0],
            "replay cost mismatch"
        );
    }
    let json = serde_json::to_string(&serde_json::json!({
        "schema": "dovod-local-optimum-v1",
        "cost_index": cost_index,
        "active_profiles": active_profiles,
        "steps": steps,
        "proof": proof,
    }))?;
    ensure!(json.len() < MAX_BYTES, "optimization report exceeds limit");
    Ok(json)
}
