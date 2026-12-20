//! Combine a total symbolic section of the ACIR relation with an independent
//! two-copy proof of output uniqueness. The spec comes from the caller.
use super::*;
use acir::native_types::Expression;
use clap::Args;
use color_eyre::eyre::WrapErr;
use std::path::PathBuf;

mod algebra;
mod construct;
use algebra::{Model, Values};

const SCHEMA: &str = "dovod-reference-bn254-v1";
const LIMIT: usize = 4 * MAX_BYTES;

#[derive(Debug, Args)]
pub(in crate::certificates) struct ReferenceArgs {
    /// Compiled ACIR artifact.
    artifact: PathBuf,
    /// Independent unsigned reference specification in JSON.
    #[arg(long)]
    spec: PathBuf,
    #[arg(long, default_value_t = 0)]
    program: usize,
    #[arg(long, default_value_t = 0)]
    circuit: usize,
    /// Replay the certificate from a file or stdin (-).
    #[arg(long, value_name = "CERTIFICATE")]
    verify: Option<PathBuf>,
}

#[derive(Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Spec {
    bits: u32,
    inputs: Vec<(String, u32)>,
    selectors: Vec<u32>,
    cases: Vec<Case>,
}

#[derive(Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Case {
    // All operations are evaluated in this case. Only denominators of
    // these operations are required nonzero in its input domain.
    divisions: Vec<(String, String, String, String)>,
    outputs: Vec<(String, u32)>,
}

#[derive(Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Statement {
    schema: String,
    artifact_sha256: String,
    program: usize,
    circuit: usize,
    fixed: String,
    spec: Spec,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Certificate {
    statement: Statement,
    uniqueness: Steps,
    constructions: Vec<Vec<(u32, Recipe)>>,
}

// Slot numbers are internal to a case. Input order, then (q,r) for
// each division in order. Never read arbitrary polynomials from a proof.
#[derive(Clone, Copy, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Recipe {
    Zero {},
    Slot { slot: usize },
    Inverse { slot: usize },
    High { slot: usize },
    Low { slot: usize },
    Solve { row: usize },
}

fn bind(c: &Circuit<F>, spec: &Spec) -> Result<()> {
    ensure!((1..=128).contains(&spec.bits), "expected width in 1..=128");
    ensure!(
        (1..=64).contains(&spec.inputs.len()) && spec.selectors.len() <= 4,
        "input count out of range"
    );
    ensure!(
        spec.cases.len() == 1usize << spec.selectors.len(),
        "need exactly one case per selector assignment"
    );
    let inputs: BTreeSet<_> = spec
        .inputs
        .iter()
        .map(|t| Witness(t.1))
        .chain(spec.selectors.iter().copied().map(Witness))
        .collect();
    ensure!(
        inputs.len() == spec.inputs.len() + spec.selectors.len() && inputs == c.circuit_arguments(),
        "input layout mismatch"
    );
    ensure!(
        !c.return_values.0.is_empty() && c.return_values.0.is_disjoint(&inputs),
        "expected separate return witnesses"
    );
    for case in &spec.cases {
        let outputs: BTreeSet<_> = case.outputs.iter().map(|t| Witness(t.1)).collect();
        ensure!(
            outputs == c.return_values.0 && outputs.len() == case.outputs.len(),
            "output layout mismatch"
        );
        ensure!(case.divisions.len() <= 64, "too many divisions");
    }
    ensure!(c.opcodes.len() <= 4096, "reference circuit too large");
    let mut terms = 0;
    for (id, op) in c.opcodes.iter().enumerate() {
        match op {
            Opcode::AssertZero(e) if local_width(e) => {
                terms += e.linear_combinations.len() + e.mul_terms.len()
            }
            Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                input: FunctionInput::Witness(_),
                num_bits,
            }) if *num_bits <= 253 => {}
            Opcode::BrilligCall { .. } => {}
            _ => bail!("unsupported reference opcode or width at E{id}"),
        }
    }
    ensure!(
        terms * spec.cases.len() <= 65_536,
        "reference work limit exceeded"
    );
    Ok(())
}

fn replay_case(
    c: &Circuit<F>,
    model: &Model,
    mut values: Values,
    proof: &[(u32, Recipe)],
) -> Result<usize> {
    let mut work = 2_000_000usize;
    for &(id, recipe) in proof {
        let w = Witness(id);
        ensure!(!values.contains_key(&w), "reassigned w{id}");
        let v = model
            .value(c, &values, w, recipe, &mut work)
            .ok_or_else(|| eyre!("invalid construction for w{id}"))?;
        values.insert(w, v);
    }
    ensure!(
        values
            .keys()
            .copied()
            .eq(crate::translate::circuit_witnesses(c)),
        "incomplete or extraneous assignment"
    );
    let mut checked = 0;
    for (id, op) in c.opcodes.iter().enumerate() {
        match op {
            Opcode::AssertZero(e) => {
                let row = model.evaluate(e, &values, None, &mut work);
                ensure!(
                    row.is_some_and(|p| p.is_empty()),
                    "reference identity unproved at E{id}"
                );
            }
            Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                input: FunctionInput::Witness(w),
                num_bits,
            }) => {
                ensure!(
                    model.in_range(&values[w], *num_bits),
                    "reference range unproved at E{id}"
                );
            }
            Opcode::BrilligCall { .. } => continue,
            _ => bail!("unsupported E{id}"),
        }
        checked += 1;
    }
    Ok(checked)
}

pub(in crate::certificates) fn run(args: ReferenceArgs) -> Result<String> {
    let (program, digest) = load(&args.artifact, args.program)?;
    let c = program
        .functions
        .get(args.circuit)
        .ok_or_else(|| eyre!("circuit out of range"))?;
    let spec: Spec = serde_json::from_slice(&read(&args.spec, 64 * 1024, false)?)?;
    bind(c, &spec)?;
    let statement = Statement {
        schema: SCHEMA.into(),
        artifact_sha256: digest,
        program: args.program,
        circuit: args.circuit,
        fixed: CliFixedMode::AllParams.as_str().into(),
        spec,
    };
    let mut supplied = None;
    let mut constructions = Vec::new();
    if let Some(path) = &args.verify {
        let raw = read(path, LIMIT, true)?;
        ensure!(
            raw.trim_ascii_start().starts_with(b"{"),
            "expected reference certificate"
        );
        let proof: Certificate = serde_json::from_slice(&raw)?;
        ensure!(proof.statement == statement, "reference statement mismatch");
        ensure!(
            proof.constructions.len() == statement.spec.cases.len(),
            "case count mismatch"
        );
        supplied = Some(proof.uniqueness);
        constructions = proof.constructions;
    }
    let mut graph = Graph::default();
    graph.build_for(
        args.circuit,
        &program,
        Scope::Returns(CliFixedMode::AllParams),
        supplied,
        None,
    )?;
    let node = &graph.nodes[&args.circuit];
    ensure!(
        node.cuts
            .keys()
            .copied()
            .eq(c.return_values.0.iter().copied()),
        "missing output uniqueness proof"
    );
    let mut checked = 0;
    let mut domain_size = num_bigint::BigUint::default();
    for (mask, case) in statement.spec.cases.iter().enumerate() {
        let (model, initial) = Model::new(&statement.spec, case, mask)?;
        domain_size += model.domain_size(&statement.spec);
        if args.verify.is_none() {
            constructions.push(construct::find(c, &model, initial.clone())?);
        }
        checked += replay_case(c, &model, initial, &constructions[mask])
            .wrap_err_with(|| format!("reference case {mask}"))?;
    }
    if args.verify.is_some() {
        return Ok(serde_json::json!({
            "status":"verified",
            "property":"total_output_correctness_on_domain",
            "statement":statement,
            "domain_size":domain_size.to_string(),
            "cases":constructions.len(),
            "constraint_checks":checked,
            "outputs":c.return_values.0.len(),
            "uniqueness_steps":node.steps.len()
        })
        .to_string());
    }
    let certificate = Certificate {
        statement,
        uniqueness: graph.take_root(args.circuit),
        constructions,
    };
    let json = serde_json::to_string(&certificate)?;
    ensure!(json.len() < LIMIT, "reference proof too large");
    Ok(json)
}
