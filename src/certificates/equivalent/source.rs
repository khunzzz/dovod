//! Evaluate a closed arithmetic fragment directly from text. The source
//! sets the domain and order of all coordinates before ACIR replay.
use super::*;
use sha2::{Digest, Sha256};

mod syntax;

#[derive(Debug, Args)]
pub(in crate::certificates) struct SourceArgs {
    /// Compiled Noir artifact (program 0, entry function 0).
    artifact: PathBuf,
    /// Independent arithmetic reference, a single fn main.
    source: PathBuf,
    /// Replay a supplied certificate, or - for stdin.
    #[arg(long, value_name = "CERTIFICATE")]
    verify: Option<PathBuf>,
}

#[derive(Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Claim {
    schema: String,
    artifact_sha256: String,
    source_sha256: String,
    fixed: String,
    inputs: Vec<Input>,
    outputs: Vec<u32>,
}

#[derive(Serialize, Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Input {
    name: String,
    index: Option<u32>,
    public: bool,
    boolean: bool,
    witness: u32,
}

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
struct Proof {
    statement: Claim,
    steps: Vec<Step>,
}

struct Reference {
    inputs: Vec<Input>,
    values: BTreeMap<Witness, Poly>,
    outputs: Vec<Poly>,
}

pub(in crate::certificates) fn run(args: SourceArgs) -> Result<String> {
    let bytes = read(&args.source, 256 * 1024, false)?;
    let mut ring = Ring::default();
    let reference = syntax::evaluate(std::str::from_utf8(&bytes)?, &mut ring)?;
    let (program, artifact_sha256) = load(&args.artifact, 0)?;
    let c = program
        .functions
        .first()
        .ok_or_else(|| eyre!("missing entry function"))?;
    let ranges = inspect(c)?;
    ensure!(
        c.public_parameters.0.is_disjoint(&c.private_parameters)
            && c.circuit_arguments()
                .into_iter()
                .eq(reference.values.keys().copied()),
        "expected consecutive input witnesses from w0"
    );
    for input in &reference.inputs {
        let w = input.witness;
        ensure!(
            c.public_parameters.0.contains(&Witness(w)) == input.public
                && ranges.get(&w).copied() == input.boolean.then_some(1),
            "source input visibility or domain mismatch for w{w}"
        );
    }
    let start = reference.inputs.len() as u32;
    let outputs = start..start + reference.outputs.len() as u32;
    ensure!(
        c.return_values.0.iter().map(|w| w.0).eq(outputs.clone()),
        "expected consecutive returns immediately after the inputs"
    );
    let statement = Claim {
        schema: "dovod-source-bn254-v1".into(),
        artifact_sha256,
        source_sha256: format!(
            "{:064x}",
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(&bytes))
        ),
        fixed: "all-params".into(),
        inputs: reference.inputs,
        outputs: outputs.collect(),
    };
    let proof = if let Some(path) = &args.verify {
        let raw = read(path, LIMIT, true)?;
        ensure!(
            raw.trim_ascii_start().starts_with(b"{"),
            "expected source certificate"
        );
        let p: Proof = serde_json::from_slice(&raw)?;
        ensure!(p.statement == statement, "source statement mismatch");
        p
    } else {
        Proof {
            statement,
            steps: plan::build(c)?,
        }
    };
    let checked = replay::check(c, &proof.steps, reference.values, &mut ring)?;
    for (&w, expected) in proof.statement.outputs.iter().zip(reference.outputs) {
        ensure!(
            ring.identical(&checked.values[&Witness(w)], &expected)?,
            "source identity unproved for w{w}"
        );
    }
    if args.verify.is_some() {
        return Ok(serde_json::json!({
            "status":"verified", "property":"total_output_agreement_with_source",
            "statement":proof.statement, "free_parameters":checked.free,
            "constraint_checks":checked.checked, "interned_definitions":ring.definitions(),
            "diagram_checks":ring.diagram_checks, "diagram_nodes":ring.diagram_nodes,
        })
        .to_string());
    }
    let output = serde_json::to_string(&proof)?;
    ensure!(output.len() < LIMIT, "source certificate too large");
    Ok(output)
}
