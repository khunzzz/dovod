//! Exact equivalence on a shared input domain. A triangular parametrization
//! describes ALL solutions and constructs at least one for every input.
//! Free parameters on the two sides always use disjoint indeterminates.
use super::{command::read, local::load, polynomial::add};
use crate::{translate::circuit_witnesses, weighted::MAX_BYTES};
use acir::{
    AcirField, FieldElement as F,
    circuit::{
        Circuit, Opcode,
        opcodes::{BlackBoxFuncCall, FunctionInput},
    },
    native_types::{Expression, Witness},
};
use clap::Args;
use color_eyre::eyre::{Result, WrapErr, bail, ensure, eyre};
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, BTreeSet},
    path::PathBuf,
};

mod plan;
pub(in crate::certificates) mod polynomial;
mod replay;
mod source;
use polynomial::{Poly, Ring};
pub(super) use source::{SourceArgs, run as source};

const SCHEMA: &str = "dovod-equivalent-bn254-v1";
const LIMIT: usize = 4 * MAX_BYTES;
const BLOCK: usize = 64;

#[derive(Debug, Args)]
pub(super) struct EquivalentArgs {
    /// First compiled Noir artifact.
    left: PathBuf,
    /// Second compiled Noir artifact.
    right: PathBuf,
    #[arg(long, default_value_t = 0)]
    left_program: usize,
    #[arg(long, default_value_t = 0)]
    right_program: usize,
    #[arg(long, default_value_t = 0)]
    left_circuit: usize,
    #[arg(long, default_value_t = 0)]
    right_circuit: usize,
    /// Complete input bijection, repeat per pair. Default: increasing witness order.
    #[arg(long,value_parser=parse_pair,value_name="LEFT:RIGHT")]
    input: Vec<(u32, u32)>,
    /// Complete return bijection, repeat per pair. Default: increasing witness order.
    #[arg(long,value_parser=parse_pair,value_name="LEFT:RIGHT")]
    output: Vec<(u32, u32)>,
    /// Verify a supplied certificate, or - for stdin. No schedule search.
    #[arg(long, value_name = "CERTIFICATE")]
    verify: Option<PathBuf>,
}

fn parse_pair(s: &str) -> std::result::Result<(u32, u32), String> {
    let (a, b) = s.split_once(':').ok_or("expected LEFT:RIGHT")?;
    Ok((
        a.parse().map_err(|_| "invalid left witness")?,
        b.parse().map_err(|_| "invalid right witness")?,
    ))
}

#[derive(Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Side {
    artifact_sha256: String,
    program: usize,
    circuit: usize,
}
#[derive(Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Statement {
    schema: String,
    left: Side,
    right: Side,
    fixed: String,
    inputs: Vec<(u32, u32)>,
    outputs: Vec<(u32, u32)>,
    // Direct input ranges, indexed by the left witness. No other domain
    // restriction is allowed. All remaining constraints must be identities.
    ranges: Vec<(u32, u32)>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Certificate {
    statement: Statement,
    left: Vec<Step>,
    right: Vec<Step>,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields, rename_all = "snake_case")]
enum Step {
    Free(u32),
    Solve { rows: Vec<usize>, wires: Vec<u32> },
}

fn bind_pairs(
    a: &BTreeSet<Witness>,
    b: &BTreeSet<Witness>,
    mut pairs: Vec<(u32, u32)>,
) -> Result<Vec<(u32, u32)>> {
    if pairs.is_empty() {
        pairs = a.iter().zip(b).map(|(x, y)| (x.0, y.0)).collect();
    }
    pairs.sort_unstable();
    ensure!(
        pairs.iter().map(|p| Witness(p.0)).eq(a.iter().copied())
            && pairs.len() == b.len()
            && pairs.iter().map(|p| Witness(p.1)).collect::<BTreeSet<_>>() == *b,
        "expected a complete witness bijection"
    );
    Ok(pairs)
}

fn inspect(c: &Circuit<F>) -> Result<BTreeMap<u32, u32>> {
    ensure!(!c.return_values.0.is_empty(), "need at least one return");
    ensure!(
        c.opcodes.len() <= 65_536 && circuit_witnesses(c).len() <= 65_536,
        "equivalence size limit"
    );
    let inputs = c.circuit_arguments();
    let mut bounds = BTreeMap::<u32, u32>::new();
    let mut terms = 0;
    for (id, op) in c.opcodes.iter().enumerate() {
        match op {
            Opcode::AssertZero(e) => {
                let size = e.mul_terms.len() + e.linear_combinations.len();
                ensure!(size <= 256, "E{id} too wide");
                terms += size;
            }
            Opcode::BrilligCall { .. } => {}
            Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                input: FunctionInput::Witness(w),
                num_bits,
            }) if (1..=253).contains(num_bits) => {
                if inputs.contains(w) {
                    let b = bounds.entry(w.0).or_insert(*num_bits);
                    *b = (*b).min(*num_bits);
                }
            }
            _ => bail!("unsupported equivalence opcode at E{id}"),
        }
    }
    ensure!(terms <= 262_144, "too many terms");
    Ok(bounds)
}

pub(super) fn run(args: EquivalentArgs) -> Result<String> {
    let (lp, lhash) = load(&args.left, args.left_program)?;
    let (rp, rhash) = load(&args.right, args.right_program)?;
    let l = lp
        .functions
        .get(args.left_circuit)
        .ok_or_else(|| eyre!("invalid left circuit"))?;
    let r = rp
        .functions
        .get(args.right_circuit)
        .ok_or_else(|| eyre!("invalid right circuit"))?;
    let lb = inspect(l)?;
    let rb = inspect(r)?;
    let inputs = bind_pairs(&l.circuit_arguments(), &r.circuit_arguments(), args.input)?;
    let outputs = bind_pairs(&l.return_values.0, &r.return_values.0, args.output)?;
    ensure!(
        inputs.iter().all(|(a, b)| lb.get(a) == rb.get(b)),
        "input range mismatch"
    );
    let statement = Statement {
        schema: SCHEMA.into(),
        left: Side {
            artifact_sha256: lhash,
            program: args.left_program,
            circuit: args.left_circuit,
        },
        right: Side {
            artifact_sha256: rhash,
            program: args.right_program,
            circuit: args.right_circuit,
        },
        fixed: "all-params".into(),
        inputs,
        outputs,
        ranges: lb.iter().map(|(&w, &b)| (w, b)).collect(),
    };
    let proof = if let Some(path) = &args.verify {
        let raw = read(path, LIMIT, true)?;
        ensure!(
            raw.trim_ascii_start().starts_with(b"{"),
            "expected equivalence certificate"
        );
        let p: Certificate = serde_json::from_slice(&raw)?;
        ensure!(p.statement == statement, "equivalence statement mismatch");
        p
    } else {
        Certificate {
            statement,
            left: plan::build(l)?,
            right: plan::build(r)?,
        }
    };

    let mut ring = Ring::default();
    let (mut a, mut b) = (BTreeMap::new(), BTreeMap::new());
    for &(x, y) in &proof.statement.inputs {
        let var = ring.fresh(lb.get(&x).copied());
        a.insert(Witness(x), var.clone());
        b.insert(Witness(y), var);
    }
    let left = replay::check(l, &proof.left, a, &mut ring).wrap_err("left parametrization")?;
    let right = replay::check(r, &proof.right, b, &mut ring).wrap_err("right parametrization")?;
    for &(x, y) in &proof.statement.outputs {
        ensure!(
            ring.identical(&left.values[&Witness(x)], &right.values[&Witness(y)])?,
            "output identity unproved for w{x} and w{y}"
        );
    }
    if args.verify.is_some() {
        return Ok(serde_json::json!({
            "status":"verified","property":"total_output_equivalence_on_domain",
            "statement":proof.statement,
            "free_parameters":[left.free,right.free],
            "constraint_checks":[left.checked,right.checked],
            "interned_definitions":ring.definitions(),
            "diagram_checks":ring.diagram_checks, "diagram_nodes":ring.diagram_nodes,
        })
        .to_string());
    }
    let output = serde_json::to_string(&proof)?;
    ensure!(output.len() < LIMIT, "equivalence certificate too large");
    Ok(output)
}
