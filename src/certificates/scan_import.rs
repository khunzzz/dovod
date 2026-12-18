//! A scan report is an untrusted source of coefficients, never an authority
//! for the equations or claim. The original artifact determines both.
use super::{
    polynomial::{Poly, add, variable},
    statement::Problem,
    synthesis,
};
use crate::{
    field::field_modulus,
    report::QUADRATIC_SCHEMA_VERSION,
    weighted::{self, schema::Certificate},
};
use color_eyre::eyre::{Result, WrapErr, ensure, eyre};
use serde::Deserialize;

#[derive(Deserialize)]
struct Scan {
    schema_version: u32,
    fixed_mode: String,
    programs: Vec<Program>,
}
#[derive(Deserialize)]
struct Program {
    circuits: Vec<Circuit>,
}
#[derive(Deserialize)]
struct Circuit {
    index: usize,
    targets: Vec<Target>,
}
#[derive(Deserialize)]
struct Target {
    witness_index: u32,
    category: String,
    #[serde(default)]
    quadratic_proof: Vec<Factor>,
}
use crate::translate::quadratic::Factor;

pub(super) fn convert(problem: &Problem, bytes: &[u8]) -> Result<Certificate> {
    let scan: Scan = serde_json::from_slice(bytes).wrap_err("invalid scan report")?;
    let s = &problem.statement;
    ensure!(
        scan.schema_version == QUADRATIC_SCHEMA_VERSION && scan.fixed_mode == s.fixed,
        "expected schema 4 with the requested fixed mode"
    );
    let circuit = scan
        .programs
        .get(s.program)
        .and_then(|p| p.circuits.get(s.circuit))
        .filter(|c| c.index == s.circuit)
        .ok_or_else(|| eyre!("missing scan circuit"))?;
    let mut matching = circuit
        .targets
        .iter()
        .filter(|t| t.witness_index == s.witness && t.category == "output");
    let t = matching
        .next()
        .ok_or_else(|| eyre!("missing scan output"))?;
    ensure!(
        matching.next().is_none() && (1..=4096).contains(&t.quadratic_proof.len()),
        "expected one output with quadratic evidence"
    );
    from_factors(problem, &t.quadratic_proof)
}

pub(super) fn from_factors(problem: &Problem, source: &[Factor]) -> Result<Certificate> {
    let s = &problem.statement;
    let mut factors = vec![Poly::new(); s.opcodes.len()];
    let modulus = field_modulus();
    for f in source {
        let index = s
            .opcodes
            .binary_search(&f.opcode)
            .map_err(|_| eyre!("invalid source opcode"))?;
        let width = s.witnesses.len();
        let m = match f.multiplier_witness {
            Some(w) => variable(
                width,
                s.witnesses
                    .iter()
                    .position(|&id| id == w)
                    .ok_or_else(|| eyre!("unknown multiplier witness"))?,
            ),
            None => vec![0; width],
        };
        add(
            &mut factors[index],
            m,
            weighted::residue(&f.coefficient, &modulus)?,
        );
    }
    synthesis::recover(problem, 0, factors)
}
