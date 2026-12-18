//! Trust boundary: no generator, fixed wire, or goal comes from a certificate.
use super::{
    Statement,
    command::Claim,
    polynomial::{Poly, add, variable},
};
use crate::{cli::CliFixedMode, weighted::schema::Profile};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode, Program},
    native_types::Witness,
};
use base64::{Engine, engine::general_purpose::STANDARD};
use color_eyre::eyre::{Result, WrapErr, bail, ensure, eyre};
use serde::Deserialize;
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet},
    io::Read,
};

const MAX_EXPANDED: u64 = 8 * 1024 * 1024;
const MAX_VARIABLES: usize = 64;
const MAX_OPCODES: usize = 256;
const MAX_TERMS: usize = 4096;
const MAX_STEPS: usize = 16;

#[derive(Deserialize)]
struct Artifact {
    bytecode: Option<String>,
    functions: Option<Vec<Function>>,
}
#[derive(Deserialize)]
struct Function {
    bytecode: String,
}

pub(super) fn decode(bytes: &[u8], index: usize) -> Result<Program<F>> {
    decode_bounded(bytes, index, MAX_EXPANDED)
}

pub(super) fn decode_bounded(bytes: &[u8], index: usize, limit: u64) -> Result<Program<F>> {
    let artifact: Artifact = serde_json::from_slice(bytes).wrap_err("invalid artifact")?;
    let data = match (&artifact.bytecode, &artifact.functions) {
        (Some(s), None) if index == 0 => s,
        (None, Some(fs)) => {
            &fs.get(index)
                .ok_or_else(|| eyre!("program index out of range"))?
                .bytecode
        }
        _ => bail!("expected one artifact type and a valid program index"),
    };
    decode_data(data, limit).map(|(p, _)| p)
}

pub(super) fn programs(bytes: &[u8]) -> Result<Vec<String>> {
    let artifact: Artifact = serde_json::from_slice(bytes).wrap_err("invalid artifact")?;
    match (artifact.bytecode, artifact.functions) {
        (Some(s), None) => Ok(vec![s]),
        (None, Some(fs)) if !fs.is_empty() => Ok(fs.into_iter().map(|f| f.bytecode).collect()),
        _ => bail!("expected a Noir program or non-empty contract"),
    }
}

pub(super) fn decode_data(data: &str, limit: u64) -> Result<(Program<F>, bool)> {
    let compressed = STANDARD
        .decode(data)
        .wrap_err("invalid bytecode encoding")?;
    // The pinned ACIR parser inflates gzip to a Vec internally. Bound the
    // expanded payload before delegating decoding to that same parser.
    let gz = flate2::read::GzDecoder::new(compressed.as_slice());
    let size = std::io::copy(&mut gz.take(limit + 1), &mut std::io::sink())?;
    ensure!(size <= limit, "expanded bytecode exceeds limit");
    let program = Program::deserialize_program(&compressed).wrap_err("invalid ACIR bytecode")?;
    Ok((program, size <= MAX_EXPANDED))
}

pub(super) struct Problem {
    pub statement: Statement,
    pub generators: Vec<Poly>,
}

impl Problem {
    pub fn bind(bytes: &[u8], program: &Program<F>, claim: &Claim) -> Result<Self> {
        ensure!(claim.via.len() < MAX_STEPS, "too many via steps");
        ensure!(claim.profile.len() < 64, "too many profiles");

        let c = program
            .functions
            .get(claim.circuit)
            .ok_or_else(|| eyre!("circuit index out of range"))?;
        ensure!(
            c.return_values.0.contains(&Witness(claim.witness)),
            "target must be an ACIR return witness"
        );
        ensure!(c.opcodes.len() <= MAX_OPCODES, "too many opcodes");
        let (inputs, witnesses) = layout(c, claim)?;
        let positions: BTreeMap<_, _> =
            witnesses.iter().enumerate().map(|(i, &w)| (w, i)).collect();
        let width = witnesses.len();
        let mut profiles = vec![Profile {
            weights: vec![1; width],
            budget: claim.degree.into(),
        }];
        for profile in &claim.profile {
            ensure!(
                profile.weights.len() == width,
                "expected {width} weights per profile"
            );
            profiles.push(profile.clone());
        }
        let mut generators = Vec::new();
        let mut opcodes = Vec::new();
        for (index, op) in c.opcodes.iter().enumerate() {
            let Opcode::AssertZero(e) = op else {
                bail!("only AssertZero is supported")
            };
            let mut row = Poly::new();
            add(&mut row, vec![0; width], e.q_c);
            for &(k, w) in &e.linear_combinations {
                add(&mut row, variable(width, positions[&w.0]), k);
            }
            for &(k, u, v) in &e.mul_terms {
                let mut m = variable(width, positions[&u.0]);
                m[positions[&v.0]] += 1;
                add(&mut row, m, k);
            }
            // Zero identities need no factors, but opcode numbers must not shift.
            if !row.is_empty() {
                generators.push(row);
                opcodes.push(index);
            }
        }
        ensure!(!generators.is_empty(), "no nonzero arithmetic generators");
        let statement = Statement {
            artifact_sha256: format!(
                "{:064x}",
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(bytes))
            ),
            program: claim.program,
            circuit: claim.circuit,
            fixed: claim.fixed.as_str().into(),
            witness: claim.witness,
            via: claim.via.clone(),
            witnesses,
            inputs,
            opcodes,
            profiles,
        };
        Ok(Self {
            statement,
            generators,
        })
    }

    pub fn target(&self, step: usize) -> Poly {
        let s = &self.statement;
        let witness = s.via.get(step).unwrap_or(&s.witness);
        let position = s
            .witnesses
            .iter()
            .position(|w| w == witness)
            .expect("layout includes every requested witness");
        Poly::from([(variable(s.witnesses.len(), position), F::one())])
    }
}

/// Order = fixed inputs, then prior lemmas in proof order, then other witnesses.
/// Each step may depend only on the prefix that has already been certified.
fn layout(c: &Circuit<F>, claim: &Claim) -> Result<(usize, Vec<u32>)> {
    let public = &c.public_parameters.0;
    ensure!(
        public.is_disjoint(&c.private_parameters),
        "overlapping parameter sets"
    );
    ensure!(
        public.len() + c.private_parameters.len() <= MAX_VARIABLES
            && c.return_values.0.len() <= MAX_VARIABLES,
        "too many parameters or outputs"
    );
    let mut all: BTreeSet<_> = c
        .circuit_arguments()
        .into_iter()
        .chain(c.return_values.0.iter().copied())
        .map(|w| w.0)
        .collect();
    let mut terms = 0;
    for op in &c.opcodes {
        let Opcode::AssertZero(e) = op else {
            bail!("only AssertZero is supported")
        };
        terms += 1 + e.mul_terms.len() + e.linear_combinations.len();
        ensure!(terms <= MAX_TERMS, "too many arithmetic terms");
        all.extend(e.linear_combinations.iter().map(|(_, w)| w.0));
        all.extend(e.mul_terms.iter().flat_map(|(_, a, b)| [a.0, b.0]));
    }
    ensure!(all.len() <= MAX_VARIABLES, "too many arithmetic variables");
    let fixed = match claim.fixed {
        CliFixedMode::Public => public.clone(),
        CliFixedMode::AllParams => c.circuit_arguments(),
    };
    let inputs = fixed.len();
    let mut order = Vec::with_capacity(all.len());
    for w in fixed {
        all.remove(&w.0);
        order.push(w.0);
    }
    for &w in &claim.via {
        ensure!(
            w != claim.witness && all.remove(&w),
            "invalid via witness: {w}"
        );
        order.push(w);
    }
    order.extend(all);
    Ok((inputs, order))
}
