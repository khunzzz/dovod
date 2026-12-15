//! Closed positive proofs: reconstruct a candidate, then verify it independently.
use crate::{
    artifact::LoadedArtifact,
    cli::{CliFixedMode, CliOutputFormat, CliTargetMode, ScanArgs},
    report::ProgramReport,
    targets::TargetCategory,
};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Opcode, Program},
};
use color_eyre::eyre::{Result, bail, ensure, eyre};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;

const VERSION: &str = "1.0.0-rc.4+9cdc6086c58086e35cd2ff3ff3f18d42112277f3";
const CATALOG: &str = include_str!("positive_replay/catalog.json");
#[derive(Clone, Deserialize)]
#[serde(deny_unknown_fields)]
struct Reference {
    id: String,
    sha: String,
    #[serde(deserialize_with = "Program::deserialize_program_base64")]
    bytecode: Program<F>,
}
struct Entry {
    id: String,
    sha: String,
    bytecode: Program<F>,
    coefficients: Vec<Vec<Vec<u32>>>,
    trace: Vec<(usize, usize, String)>,
}
#[derive(Debug, Serialize, PartialEq, Eq)]
pub(crate) struct Receipt {
    id: String,
    // Digest of the reference, not of the user's JSON serialization.
    sha: String,
    scope: &'static str,
    checks: Vec<Check>,
}
#[derive(Debug, Serialize, PartialEq, Eq)]
struct Check {
    function: usize,
    witness: usize,
    opcode: usize,
    step: String,
    lane: usize,
    coefficients: Vec<u32>,
}
fn catalog() -> Result<Vec<Reference>> {
    let entries: Vec<Reference> = serde_json::from_str(CATALOG)?;
    ensure!(entries.len() == 24, "incomplete composition catalog");
    Ok(entries)
}
fn controls() -> Result<Vec<Reference>> {
    let entries: Vec<Reference> =
        serde_json::from_str(include_str!("positive_replay/controls.json"))?;
    ensure!(entries.len() == 12, "incomplete positive controls");
    Ok(entries)
}
pub(crate) fn validate_mode(a: &ScanArgs) -> Result<()> {
    ensure!(
        matches!(a.fixed, CliFixedMode::AllParams)
            && matches!(a.targets, CliTargetMode::All)
            && matches!(a.format, CliOutputFormat::Json)
            && a.no_solve
            && a.no_refine
            && !a.quadratic_proof
            && a.dump_smt.is_none(),
        "composition replay requires static all-params/all JSON without other proof modes"
    );
    Ok(())
}
pub(crate) fn replay(input: &LoadedArtifact) -> Result<Receipt> {
    let [loaded] = input.programs.as_slice() else {
        bail!("composition replay: expected one program")
    };
    ensure!(
        input.noir_version.as_deref() == Some(VERSION),
        "composition replay: version mismatch"
    );
    let mut matches = catalog()?
        .into_iter()
        .map(|r| (false, r))
        .chain(controls()?.into_iter().map(|r| (true, r)))
        .filter(|(_, e)| e.bytecode == loaded.program);
    let (extended, entry) = matches
        .next()
        .ok_or_else(|| eyre!("composition replay: outside the fixed positive collections"))?;
    ensure!(
        matches.next().is_none(),
        "composition replay: duplicate program"
    );
    let mut receipt = verify(&nodes::construct(entry)?)?;
    if extended {
        receipt.scope = "rnd024_fold_fixed_local_argument";
    }
    Ok(receipt)
}

pub(crate) mod batch;
pub(crate) mod carry;
pub(crate) mod dag;
pub(crate) mod masks;
mod nodes;
#[cfg(test)]
mod packing;
pub(crate) mod triples;
pub(crate) mod words;
#[cfg(test)]
use packing::make_entry;

// Only supplied univariate polynomials of degree <= 4. Check an entire
// product, including high coefficients which could otherwise be truncated.
fn check_identity(e: &Entry, c: &Check) -> Result<()> {
    let polys = &e.coefficients[c.function];
    let coeff = &polys[c.witness];
    let mut residual = [F::zero(); 9];
    match &e.bytecode.functions[c.function].opcodes[c.opcode] {
        Opcode::AssertZero(row) => {
            residual[0] = row.q_c;
            for &(a, x) in &row.linear_combinations {
                for (i, &v) in polys[x.witness_index() as usize].iter().enumerate() {
                    residual[i] += a * F::from(v);
                }
            }
            for &(a, x, y) in &row.mul_terms {
                for (i, &v) in polys[x.witness_index() as usize].iter().enumerate() {
                    for (j, &w) in polys[y.witness_index() as usize].iter().enumerate() {
                        residual[i + j] += a * F::from(v) * F::from(w);
                    }
                }
            }
        }
        Opcode::Call { id, inputs, .. } => {
            let p = &polys[inputs[0].witness_index() as usize];
            let q = &e.coefficients[id.as_usize()][1];
            ensure!(q.len() <= 3, "expected at most quadratic helper");
            residual[0] = F::from(q[0]);
            for (i, &x) in p.iter().enumerate() {
                residual[i] += F::from(*q.get(1).unwrap_or(&0)) * F::from(x);
                for (j, &y) in p.iter().enumerate() {
                    residual[i + j] += F::from(*q.get(2).unwrap_or(&0)) * F::from(x) * F::from(y);
                }
            }
            for (i, &x) in coeff.iter().enumerate() {
                residual[i] -= F::from(x);
            }
        }
        _ => bail!("unexpected rule"),
    }
    ensure!(
        residual.iter().all(|x| *x == F::zero()),
        "composition identity mismatch at {}/{}",
        c.function,
        c.opcode
    );
    Ok(())
}

fn verify(e: &Entry) -> Result<Receipt> {
    verify_policy(e, true)
}
fn verify_policy(e: &Entry, split_identities: bool) -> Result<Receipt> {
    let program = &e.bytecode;
    ensure!(
        program.unconstrained_functions.is_empty()
            && (2..=3).contains(&program.functions.len())
            && program.functions.len() == e.coefficients.len(),
        "unexpected programs"
    );
    let mut checks = Vec::new();
    let mut trace = e.trace.iter();
    for (i, f) in program.functions.iter().enumerate().rev() {
        let polynomials = &e.coefficients[i];
        ensure!(
            polynomials.len() == f.opcodes.len() + 1
                && polynomials.len() >= 2
                && polynomials[0] == [0, 1]
                && polynomials.iter().all(|p| !p.is_empty()
                    && p.len() <= 5
                    && (p.len() == 1 || p.last() != Some(&0))),
            "noncanonical table"
        );
        let private: Vec<_> = f
            .private_parameters
            .iter()
            .map(|x| x.witness_index())
            .collect();
        ensure!(
            f.return_values.indices() == [1]
                && if i == 0 {
                    private.is_empty() && f.public_parameters.indices() == [0]
                } else {
                    private == [0] && f.public_parameters.indices().is_empty()
                },
            "interface mismatch"
        );
        for (opcode, op) in f.opcodes.iter().enumerate() {
            let &(function, witness, ref step) =
                trace.next().ok_or_else(|| eyre!("short proof"))?;
            ensure!(
                i == function && witness > 0 && witness < polynomials.len(),
                "wrong coordinate"
            );
            let valid = |x: u32| (x as usize) < polynomials.len();
            match op {
                Opcode::AssertZero(row) => {
                    ensure!(
                        step == "row"
                            && row
                                .linear_combinations
                                .iter()
                                .all(|(_, x)| valid(x.witness_index()))
                            && row
                                .mul_terms
                                .iter()
                                .all(|(_, x, y)| valid(x.witness_index())
                                    && valid(y.witness_index())),
                        "term range"
                    );
                }
                Opcode::Call {
                    id,
                    inputs,
                    outputs,
                    predicate,
                } => {
                    ensure!(
                        step == "apply"
                            && id.as_usize() > i
                            && id.as_usize() < program.functions.len()
                            && inputs.len() == 1
                            && valid(inputs[0].witness_index())
                            && outputs.len() == 1
                            && outputs[0].witness_index() as usize == witness
                            && predicate.q_c == F::one()
                            && predicate.linear_combinations.is_empty()
                            && predicate.mul_terms.is_empty(),
                        "call shape"
                    );
                }
                _ => bail!("unexpected opcode"),
            }
            checks.push(Check {
                function,
                witness,
                opcode,
                step: step.clone(),
                lane: checks.len() % 2,
                coefficients: polynomials[witness].clone(),
            });
        }
    }
    ensure!(trace.next().is_none(), "extra proof entries");
    if split_identities {
        std::thread::scope(|scope| -> Result<()> {
            let lane = |n| {
                checks
                    .iter()
                    .skip(n)
                    .step_by(2)
                    .try_for_each(|c| check_identity(e, c))
            };
            let left = scope.spawn(move || lane(0));
            let right = scope.spawn(move || lane(1));
            let l = left.join();
            let r = right.join();
            l.map_err(|_| eyre!("worker 0 failed"))??;
            r.map_err(|_| eyre!("worker 1 failed"))??;
            Ok(())
        })?;
    } else {
        for c in &checks {
            check_identity(e, c)?;
        }
    }
    // A vanishing residual only establishes existence. Derive uniqueness by
    // ordered definitions: exactly one new scalar per step, including calls.
    let mut known: Vec<_> = e
        .coefficients
        .iter()
        .map(|ps| {
            let mut a = vec![false; ps.len()];
            a[0] = true;
            a
        })
        .collect();
    for c in &checks {
        let i = c.function;
        let j = c.witness;
        let seen = &known[i];
        ensure!(!seen[j], "repeated definition");
        match &program.functions[i].opcodes[c.opcode] {
            Opcode::AssertZero(row) => {
                let mut pivot = F::zero();
                for &(k, x) in &row.linear_combinations {
                    let u = x.witness_index() as usize;
                    if u == j {
                        pivot += k;
                    } else {
                        ensure!(seen[u], "forward reference");
                    }
                }
                ensure!(
                    pivot != F::zero()
                        && row
                            .mul_terms
                            .iter()
                            .all(|(_, x, y)| seen[x.witness_index() as usize]
                                && seen[y.witness_index() as usize]),
                    "no unique pivot"
                );
            }
            Opcode::Call { id, inputs, .. } => ensure!(
                known[id.as_usize()].iter().all(|&ok| ok)
                    && seen[inputs[0].witness_index() as usize],
                "unfinished call"
            ),
            _ => bail!("unexpected step"),
        }
        known[i][j] = true;
    }
    ensure!(known.iter().flatten().all(|&ok| ok), "incomplete proof");
    Ok(Receipt {
        id: e.id.clone(),
        sha: e.sha.clone(),
        scope: "rnd009_fold_fixed_local_argument",
        checks,
    })
}
impl Receipt {
    pub(crate) fn bind(&self, reports: &[ProgramReport]) -> Result<()> {
        let [r] = reports else {
            bail!("unexpected reports")
        };
        let mut keys = BTreeMap::new();
        for c in &self.checks {
            ensure!(
                keys.insert(
                    (c.function, c.witness),
                    if c.witness == 1 {
                        TargetCategory::Output
                    } else {
                        TargetCategory::Intermediate
                    }
                )
                .is_none(),
                "duplicate proof"
            );
        }
        for f in &r.circuits {
            for target in &f.targets {
                ensure!(
                    keys.remove(&(f.index, target.witness_index as usize)) == Some(target.category),
                    "target binding mismatch"
                );
            }
        }
        ensure!(keys.is_empty(), "unmatched evidence");
        Ok(())
    }
}
#[cfg(test)]
mod node_tests;
#[cfg(test)]
mod packing_tests;
#[cfg(test)]
mod tests;
