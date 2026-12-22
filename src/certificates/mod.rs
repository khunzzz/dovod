//! Positive evidence only. Search is untrusted: even newly built proofs must
//! pass the same replay path as externally supplied proofs before any output.
pub(crate) mod auto;
mod command;
mod equivalent;
use equivalent::polynomial::diagram::tower;
pub(crate) use tower::tower_consequences;
mod finite;
mod local;
pub(crate) use local::{
    FunctionProofs, IMAGE_OPS, SCAN_LIMIT, ScanProofs, packing_consequences, partition_consequences,
};
mod math;
mod polynomial;
mod replay;
pub(crate) mod research;
mod scan_import;
mod statement;
mod synthesis;

pub(crate) use command::{ProofArgs, run, scan_proof};

use crate::weighted::schema::{Certificate, Profile};
use serde::{Deserialize, Serialize};

const SCHEMA: &str = "dovod-acir-bn254-v1";

/// The verifier constructs this from the caller's request, never from the proof.
#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Statement {
    artifact_sha256: String,
    program: usize,
    circuit: usize,
    fixed: String,
    witness: u32,
    via: Vec<u32>,
    witnesses: Vec<u32>,
    inputs: usize,
    opcodes: Vec<usize>,
    profiles: Vec<Profile>,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub(crate) struct Proof {
    schema: String,
    statement: Statement,
    steps: Vec<Certificate>,
}
