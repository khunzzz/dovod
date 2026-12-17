//! Deliberately independent of search, its pivot choices, and scan verdicts.
use super::{Proof, SCHEMA, Statement, polynomial::encode, statement::Problem};
use crate::weighted::{
    self,
    schema::{Bundle, Certificate, V2},
};
use color_eyre::eyre::{Result, WrapErr, ensure};
use serde::Serialize;

#[derive(Serialize)]
pub(super) struct Receipt<'a> {
    status: &'static str,
    scope: &'static str,
    statement: &'a Statement,
    pub(super) costs: Vec<Vec<u64>>,
}

impl Problem {
    pub fn bundle(&self, index: usize, step: &Certificate) -> Bundle {
        let s = &self.statement;
        Bundle {
            schema: V2.into(),
            variables: s.witnesses.len(),
            inputs: s.inputs + index,
            observation: encode(&self.target(index)),
            generators: self.generators.iter().map(encode).collect(),
            certificates: vec![step.clone()],
            profiles: s.profiles.clone(),
        }
    }
}

pub(super) fn verify<'a>(problem: &'a Problem, proof: &Proof) -> Result<Receipt<'a>> {
    ensure!(proof.schema == SCHEMA, "unexpected certificate schema");
    let statement = &problem.statement;
    ensure!(
        proof.statement == *statement,
        "statement mismatch: artifact, claim or policy differs"
    );
    ensure!(
        proof.steps.len() == statement.via.len() + 1,
        "invalid certificate step count"
    );
    let mut costs = Vec::with_capacity(proof.steps.len());
    // Induction: all earlier outputs are functions of the original input prefix.
    // No later witness is admitted into h until its own identity has passed.
    for (i, step) in proof.steps.iter().enumerate() {
        let report = weighted::verify(problem.bundle(i, step), false, false)
            .wrap_err_with(|| format!("proof step {i}"))?;
        ensure!(
            report.joint_indices == [0],
            "step {i} exceeds a required budget"
        );
        costs.extend(report.costs);
    }
    Ok(Receipt {
        status: "verified",
        scope: "output_uniqueness_on_satisfying_assignments",
        statement,
        costs,
    })
}
