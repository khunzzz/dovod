//! Small composable uniqueness proofs. The untrusted schedule names only
//! ACIR rows. Replay reconstructs both the variables and the coefficients.
use super::{
    command::{Claim, read},
    statement::decode_bounded,
};
use crate::{
    cli::CliFixedMode,
    translate::{OpcodeIndex, Worklist, signal_for},
    weighted::MAX_BYTES,
};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode},
    native_types::Witness,
};
use color_eyre::eyre::{Result, bail, ensure, eyre};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet, HashSet},
    path::Path,
};

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct LocalProof {
    schema: String,
    artifact_sha256: String,
    program: usize,
    circuit: usize,
    fixed: String,
    witness: u32,
    steps: Vec<Vec<usize>>,
}

type Known = BTreeSet<Witness>;

/// In the difference of two solutions constants, determined summands and
/// products of determined factors vanish. An unknown factor is never divided
/// out. Accumulate repeated columns before testing rank.
fn residual(c: &Circuit<F>, id: usize, known: &Known) -> Option<Vec<(Witness, F)>> {
    let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
        return None;
    };
    if e.mul_terms
        .iter()
        .any(|(k, x, y)| !(k.is_zero() || known.contains(x) && known.contains(y)))
    {
        return None;
    }
    let mut terms = BTreeMap::new();
    for &(k, w) in &e.linear_combinations {
        if !known.contains(&w) {
            *terms.entry(w).or_insert(F::zero()) += k;
        }
    }
    Some(terms.into_iter().filter(|(_, k)| !k.is_zero()).collect())
}

fn schedule(c: &Circuit<F>, mut known: Known, target: Witness) -> Result<Vec<Vec<usize>>> {
    let index = OpcodeIndex::new(c);
    let mut work = Worklist::new(&index, c.opcodes.len());
    let mut pairs = BTreeMap::new();
    let mut steps = Vec::new();
    while !known.contains(&target) {
        let Some(id) = work.pop() else {
            bail!("no local certificate for requested target")
        };
        let Some(row) = residual(c, id, &known) else {
            continue;
        };
        match row.as_slice() {
            [(_, _)] => steps.push(vec![id]),
            &[(x, a), (y, b)] => {
                let (other, u, v) = *pairs.entry((x, y)).or_insert((id, a, b));
                if a * v == b * u {
                    continue;
                }
                steps.push(vec![other, id]);
            }
            _ => continue,
        }
        for (w, _) in row {
            known.insert(w);
            work.notify(signal_for(w));
        }
    }
    Ok(steps)
}

/// Check every premise in order. Cache only an invertibility fact about a
/// concrete ordered coefficient matrix, never a result about any witness.
fn replay(
    c: &Circuit<F>,
    mut known: Known,
    target: Witness,
    steps: &[Vec<usize>],
) -> Result<usize> {
    let mut used = BTreeSet::new();
    let mut matrices = HashSet::new();
    let mut reused = 0;
    for block in steps {
        ensure!(!known.contains(&target), "extra local step");
        ensure!(matches!(block.len(), 1 | 2), "invalid local block size");
        let mut rows = Vec::new();
        for &id in block {
            ensure!(used.insert(id), "repeated local opcode");
            let row =
                residual(c, id, &known).ok_or_else(|| eyre!("invalid local block dependency"))?;
            ensure!(row.len() == block.len(), "invalid local block width");
            rows.push(row);
        }
        // A singleton has a nonzero coefficient by construction. A pair
        // needs the same two columns and a nonsingular constant matrix.
        if let [first, second] = rows.as_slice() {
            ensure!(
                first[0].0 == second[0].0 && first[1].0 == second[1].0,
                "invalid local block columns"
            );
            let matrix = [first[0].1, first[1].1, second[0].1, second[1].1];
            if matrices.insert(matrix) {
                let [a, b, c, d] = matrix;
                ensure!(!(a * d - b * c).is_zero(), "singular local block");
            } else {
                reused += 1;
            }
        }
        known.extend(rows[0].iter().map(|&(w, _)| w));
    }
    ensure!(known.contains(&target), "target not established");
    Ok(reused)
}

pub(super) fn run(claim: &Claim, certificate: Option<&Path>) -> Result<String> {
    let bytes = read(&claim.artifact, 8 * MAX_BYTES, false)?;
    // The local format stores sparse opcode IDs, never global exponent vectors.
    let program = decode_bounded(&bytes, claim.program, 16 * 1024 * 1024)?;
    let c = program
        .functions
        .get(claim.circuit)
        .ok_or_else(|| eyre!("circuit index out of range"))?;
    let target = Witness(claim.witness);
    ensure!(
        c.return_values.0.contains(&target),
        "target must be an ACIR return witness"
    );
    ensure!(
        c.public_parameters.0.is_disjoint(&c.private_parameters),
        "overlapping parameter sets"
    );
    ensure!(c.opcodes.len() <= 100_000, "too many local opcodes");
    for opcode in &c.opcodes {
        let Opcode::AssertZero(e) = opcode else {
            bail!("only AssertZero is supported")
        };
        ensure!(
            e.mul_terms.len() + e.linear_combinations.len() <= 64,
            "local row too wide"
        );
    }
    let known = match claim.fixed {
        CliFixedMode::Public => c.public_parameters.0.clone(),
        CliFixedMode::AllParams => c.circuit_arguments(),
    };
    let mut proof = LocalProof {
        schema: "dovod-local-bn254-v1".into(),
        artifact_sha256: format!(
            "{:064x}",
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(&bytes))
        ),
        program: claim.program,
        circuit: claim.circuit,
        fixed: claim.fixed.as_str().into(),
        witness: claim.witness,
        steps: vec![],
    };
    if let Some(path) = certificate {
        let raw = read(path, MAX_BYTES, true)?;
        ensure!(
            raw.trim_ascii_start().starts_with(b"{"),
            "expected local proof object"
        );
        let supplied: LocalProof = serde_json::from_slice(&raw)?;
        ensure!(
            supplied.schema == proof.schema
                && supplied.artifact_sha256 == proof.artifact_sha256
                && supplied.program == proof.program
                && supplied.circuit == proof.circuit
                && supplied.fixed == proof.fixed
                && supplied.witness == proof.witness,
            "local statement mismatch"
        );
        proof.steps = supplied.steps;
    } else {
        proof.steps = schedule(c, known.clone(), target)?;
    }
    let reused = replay(c, known, target, &proof.steps)?;
    if certificate.is_some() {
        return Ok(serde_json::json!({
            "status": "verified", "schema": proof.schema,
            "artifact_sha256": proof.artifact_sha256,
            "program": proof.program, "circuit": proof.circuit,
            "fixed": proof.fixed, "witness": proof.witness,
            "steps": proof.steps.len(), "reused": reused,
        })
        .to_string());
    }
    let out = serde_json::to_string(&proof)?;
    ensure!(
        out.len() < MAX_BYTES,
        "local certificate exceeds output limit"
    );
    Ok(out)
}
