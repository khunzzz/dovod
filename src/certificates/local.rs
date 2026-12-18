//! Small composable uniqueness proofs. The untrusted schedule names only
//! ACIR rows. Replay reconstructs both the variables and the coefficients.
use super::{
    auto::Trace,
    command::{Claim, read},
    math,
    statement::decode_bounded,
};
use crate::{
    cli::CliFixedMode,
    translate::{
        OpcodeIndex, Worklist,
        guarded::{Facts, pair},
        signal_for,
    },
    weighted::MAX_BYTES,
};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode, opcodes::BlackBoxFuncCall},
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

#[derive(Clone, Default)]
struct Known {
    wires: BTreeSet<Witness>,
    products: BTreeSet<(Witness, Witness)>,
}

// The producer chooses opcode IDs, not premises or conclusions. Replay
// re-derives structural facts from the artifact and checks each supplied ID
// against its own prefix. No Brillig result is a proof of a value.
fn mixed_step(
    c: &Circuit<F>,
    id: usize,
    facts: &Facts,
    known: &mut Known,
    trace: Option<&Trace>,
) -> Option<Vec<Witness>> {
    let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
        return None;
    };
    let has = |w| known.wires.contains(&w);
    if let Some(z) = facts.zero_output(id, has) {
        known.wires.insert(z);
        if let Some(t) = trace {
            math::equation(t, c, id);
            t.log(
                4,
                "zero-test",
                format_args!("E{id} + zero-product rule => Δw{} = 0", z.0),
            );
        }
        return Some(vec![z]);
    }
    if let Some((b, q, r)) = facts.gated(e, has) {
        let mut wake = vec![];
        for w in [q, r] {
            if known.products.insert(pair(b, w)) {
                wake.push(w);
            }
        }
        if !wake.is_empty() {
            if let Some(t) = trace {
                math::equation(t, c, id);
                t.log(
                    4,
                    "gated",
                    format_args!(
                        "E{id} + bit/range bounds => Δ(w{}*w{}) = Δ(w{}*w{}) = 0",
                        b.0, q.0, b.0, r.0
                    ),
                );
            }
            return Some(wake);
        }
    }
    if let Some(row) = residual(c, id, known)
        && let &[(q, k), (r, l)] = row.as_slice()
        && (facts.split(q, k, r, l, None) || facts.split(r, l, q, k, None))
    {
        known.wires.extend([q, r]);
        if let Some(t) = trace {
            math::equation(t, c, id);
            t.log(
                4,
                "split",
                format_args!("E{id} + range bounds => Δw{} = Δw{} = 0", q.0, r.0),
            );
        }
        return Some(vec![q, r]);
    }
    None
}

/// In the difference of two solutions constants, determined summands and
/// products of determined factors vanish. An unknown factor is never divided
/// out. Accumulate repeated columns before testing rank.
fn residual(c: &Circuit<F>, id: usize, known: &Known) -> Option<Vec<(Witness, F)>> {
    let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
        return None;
    };
    if e.mul_terms.iter().any(|(k, x, y)| {
        !(k.is_zero()
            || known.wires.contains(x) && known.wires.contains(y)
            || known.products.contains(&pair(*x, *y)))
    }) {
        return None;
    }
    let mut terms = BTreeMap::new();
    for &(k, w) in &e.linear_combinations {
        if !known.wires.contains(&w) {
            *terms.entry(w).or_insert(F::zero()) += k;
        }
    }
    Some(terms.into_iter().filter(|(_, k)| !k.is_zero()).collect())
}

fn schedule(
    c: &Circuit<F>,
    mut known: Known,
    target: Witness,
    index: &OpcodeIndex,
    facts: Option<&Facts>,
) -> Result<Vec<Vec<usize>>> {
    let mut work = Worklist::new(index, c.opcodes.len());
    let mut used = vec![false; c.opcodes.len()];
    let mut pairs = BTreeMap::new();
    let mut steps = Vec::new();
    while !known.wires.contains(&target) {
        let Some(id) = work.pop() else {
            bail!("no local certificate for requested target")
        };
        if used[id] {
            continue;
        }
        if let Some(facts) = facts
            && let Some(wake) = mixed_step(c, id, facts, &mut known, None)
        {
            steps.push(vec![id]);
            used[id] = true;
            for w in wake {
                work.notify(signal_for(w));
            }
            continue;
        }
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
                used[other] = true;
                steps.push(vec![other, id]);
            }
            _ => continue,
        }
        used[id] = true;
        for (w, _) in row {
            known.wires.insert(w);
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
    facts: Option<&Facts>,
    trace: Option<&Trace>,
) -> Result<usize> {
    let mut used = BTreeSet::new();
    let mut matrices = HashSet::new();
    let mut reused = 0;
    for block in steps {
        ensure!(!known.wires.contains(&target), "extra local step");
        ensure!(matches!(block.len(), 1 | 2), "invalid local block size");
        if let ([id], Some(facts)) = (block.as_slice(), facts)
            && mixed_step(c, *id, facts, &mut known, trace).is_some()
        {
            ensure!(used.insert(*id), "repeated local opcode");
            continue;
        }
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
        if let Some(t) = trace {
            math::rank(t, c, block, &rows);
        }
        known.wires.extend(rows[0].iter().map(|&(w, _)| w));
    }
    ensure!(known.wires.contains(&target), "target not established");
    Ok(reused)
}

pub(super) fn run(claim: &Claim, certificate: Option<&Path>) -> Result<String> {
    let bytes = read(&claim.artifact, 8 * MAX_BYTES, false)?;
    // The local format stores sparse opcode IDs, never global exponent vectors.
    let program = decode_bounded(&bytes, claim.program, 48 * MAX_BYTES as u64)?;
    checked(claim, &bytes, &program, certificate, None)
}

pub(super) fn checked(
    claim: &Claim,
    bytes: &[u8],
    program: &acir::circuit::Program<F>,
    certificate: Option<&Path>,
    trace: Option<&Trace>,
) -> Result<String> {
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
    ensure!(c.opcodes.len() <= 300_000, "too many local opcodes");
    let mut mixed = false;
    for opcode in &c.opcodes {
        match opcode {
            Opcode::AssertZero(e) => ensure!(
                e.mul_terms.len() + e.linear_combinations.len() <= 64,
                "local row too wide"
            ),
            Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE { .. })
            | Opcode::BrilligCall { .. } => mixed = true,
            _ => bail!("unsupported local opcode"),
        }
    }
    let known = Known {
        wires: match claim.fixed {
            CliFixedMode::Public => c.public_parameters.0.clone(),
            CliFixedMode::AllParams => c.circuit_arguments(),
        },
        ..Default::default()
    };
    let index = OpcodeIndex::new(c);
    let facts = mixed.then(|| Facts::new(c, &index));
    let limit = if mixed { 4 * MAX_BYTES } else { MAX_BYTES };
    let mut proof = LocalProof {
        schema: if mixed {
            "dovod-local-bn254-v2"
        } else {
            "dovod-local-bn254-v1"
        }
        .into(),
        artifact_sha256: format!(
            "{:064x}",
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(bytes))
        ),
        program: claim.program,
        circuit: claim.circuit,
        fixed: claim.fixed.as_str().into(),
        witness: claim.witness,
        steps: vec![],
    };
    if let Some(path) = certificate {
        let raw = read(path, limit, true)?;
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
        proof.steps = schedule(c, known.clone(), target, &index, facts.as_ref())?;
    }
    let reused = replay(c, known, target, &proof.steps, facts.as_ref(), trace)?;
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
    ensure!(out.len() < limit, "local certificate exceeds output limit");
    Ok(out)
}
