use super::{Proof, SCHEMA, replay, scan_import, statement::Problem, synthesis};
use crate::{
    cli::CliFixedMode,
    report::POSITIVE_SCHEMA_VERSION,
    weighted::{MAX_BYTES, schema::Profile},
};
use clap::{Args, Subcommand};
use color_eyre::eyre::{Result, WrapErr, ensure};
use std::{
    fs::File,
    io::{self, Read},
    path::{Path, PathBuf},
};

#[derive(Debug, Args)]
pub(crate) struct ProofArgs {
    #[command(subcommand)]
    command: Action,
}

#[derive(Debug, Args)]
pub(super) struct FunctionArgs {
    /// Compiled Noir artifact. The proof binds its exact bytes.
    pub(super) artifact: PathBuf,
    /// Zero-based program index in a contract artifact.
    #[arg(long, default_value_t = 0)]
    pub(super) program: usize,
    /// Zero-based ACIR function index. Nested functions have their own witness sets.
    #[arg(long, default_value_t = 0)]
    pub(super) circuit: usize,
    /// Replay a proof (file or - for stdin) instead of creating one.
    #[arg(long, value_name = "CERTIFICATE")]
    pub(super) verify: Option<PathBuf>,
    /// Read the selected function's proof from a matching scan report.
    #[arg(long, requires = "verify")]
    pub(super) from_scan: bool,
    /// Allow up to 16 MiB of JSON, 96 MiB of ACIR and 600,000 operations per function.
    /// Also allow mixed rows of 65–128 terms (8,192 terms total in these rows).
    #[arg(long)]
    pub(super) large: bool,
}

#[derive(Debug, Subcommand)]
enum Action {
    /// Certify all returns against an independent arithmetic subset of Noir source.
    Source(super::equivalent::SourceArgs),
    /// Prove total output equivalence of two arithmetic ACIR functions at matched inputs.
    Equivalent(super::equivalent::EquivalentArgs),
    /// Prove existence and correctness of all returns on a specified unsigned division domain.
    Reference(super::local::ReferenceArgs),
    /// Prove equality of every output and intermediate of one ACIR function at equal full inputs.
    Strong(FunctionArgs),
    /// Certify a nonempty subset of ACIR outputs and intermediates at equal full inputs.
    Coverage {
        #[command(flatten)]
        args: FunctionArgs,
        /// Require this witness to occur in the checked subset. Omit to inspect the full subset.
        #[arg(long)]
        witness: Option<u32>,
    },
    /// Produce a checked proof, or fail without a verdict. No SMT or witness values.
    Create {
        #[command(flatten)]
        claim: Claim,
        /// Compose local rank, range and guarded arithmetic steps instead of polynomial search.
        #[arg(long, conflicts_with_all = ["from_scan", "compose", "via", "profile", "degree"])]
        local: bool,
        /// Use quadratic factors from an existing schema-4 scan (JSON or -) instead of search.
        #[arg(long, conflicts_with_all = ["via", "compose"])]
        from_scan: Option<PathBuf>,
    },
    /// Exact local minimum: selected cost, total degree, row count, pathwidth.
    Optimize {
        #[command(flatten)]
        claim: Claim,
        /// 0 = total degree; 1.. = index of an additional cost profile.
        #[arg(long, default_value_t = 0)]
        cost_index: usize,
    },
    /// Rebuild the statement and check every identity. Does not run search.
    Verify {
        #[command(flatten)]
        claim: Claim,
        /// Replay a local proof on the original ACIR, without schedule search.
        #[arg(long, conflicts_with_all = ["compose", "via", "profile", "degree", "bundle"])]
        local: bool,
        /// Extract one local proof from a compact `prove --shared` report.
        #[arg(long, requires = "local", conflicts_with = "from_scan")]
        from_prove: bool,
        /// Bound certificate file, or - for stdin.
        certificate: PathBuf,
        /// Extract positive_proof (schema 8) or one --local proof (schema 10).
        #[arg(long)]
        from_scan: bool,
        /// Emit an unbound proof-check v2 bundle instead of a receipt (single step only).
        #[arg(long)]
        bundle: bool,
    },
}

#[derive(Debug, Args)]
pub(super) struct Claim {
    /// Original compiled Noir artifact; SHA-256 binds its exact bytes.
    pub(super) artifact: PathBuf,
    /// Zero-based program number in a contract artifact.
    #[arg(long, default_value_t = 0)]
    pub program: usize,
    /// Zero-based ACIR function number in the selected program.
    #[arg(long, default_value_t = 0)]
    pub circuit: usize,
    /// Required ACIR return witness number, not the SMT signal number.
    #[arg(long)]
    pub witness: u32,
    #[arg(long, value_enum, default_value = "all-params")]
    pub fixed: CliFixedMode,
    /// Intermediate witness to certify first (repeat in dependency order).
    #[arg(long)]
    pub via: Vec<u32>,
    /// Build or accept a checked chain of intermediate lemmas (total degree only).
    #[arg(long, conflicts_with_all = ["via", "profile"])]
    pub compose: bool,
    /// Maximum total degree per product in each local identity.
    #[arg(long,default_value_t=2,value_parser=clap::value_parser!(u8).range(1..=4))]
    pub degree: u8,
    /// Additional joint budget in statement witness order, e.g. 5:1,2,1 (repeatable).
    #[arg(long,value_parser=parse_profile,value_name="BUDGET:WEIGHTS")]
    pub profile: Vec<Profile>,
}

fn parse_profile(spec: &str) -> Result<Profile, String> {
    let (budget, weights) = spec.split_once(':').ok_or("expected BUDGET:WEIGHTS")?;
    let budget = budget.parse().map_err(|_| "expected a u64 budget")?;
    let weights = weights
        .split(',')
        .map(str::parse::<u32>)
        .collect::<Result<Vec<_>, _>>()
        .map_err(|_| "expected comma-separated u32 weights")?;
    Ok(Profile { budget, weights })
}

pub(super) fn read(path: &Path, limit: usize, stdin: bool) -> Result<Vec<u8>> {
    let reader: Box<dyn Read> = if stdin && path == Path::new("-") {
        Box::new(io::stdin().lock())
    } else {
        Box::new(File::open(path).wrap_err_with(|| format!("cannot open {}", path.display()))?)
    };
    let mut bytes = Vec::new();
    reader.take((limit + 1) as u64).read_to_end(&mut bytes)?;
    ensure!(bytes.len() <= limit, "input exceeds {limit} bytes");
    Ok(bytes)
}

fn load(claim: Claim, supplied: Option<&Proof>) -> Result<Problem> {
    let bytes = read(&claim.artifact, 8 * MAX_BYTES, false)?;
    bind(&bytes, claim, supplied)
}

fn bind(bytes: &[u8], mut claim: Claim, supplied: Option<&Proof>) -> Result<Problem> {
    let program = super::statement::decode(bytes, claim.program)?;
    if claim.compose {
        // Only the lemma order is a hint. The verifier validates the layout
        // and every dependency; it never needs to run the producer's search.
        claim.via = match supplied {
            Some(proof) => proof.statement.via.clone(),
            None => {
                let flat = Problem::bind(bytes, &program, &claim)?;
                let order = synthesis::composition::order(&flat);
                if order.is_empty() {
                    return Ok(flat);
                }
                order
            }
        };
    }
    Problem::bind(bytes, &program, &claim)
}

fn create(problem: &Problem, from_scan: Option<PathBuf>) -> Result<Proof> {
    let steps = if let Some(path) = from_scan {
        vec![scan_import::convert(
            problem,
            &read(&path, 4 * MAX_BYTES, true)?,
        )?]
    } else {
        synthesis::prove(problem)?
    };
    checked(problem, steps)
}

pub(super) fn checked(
    problem: &Problem,
    steps: Vec<crate::weighted::schema::Certificate>,
) -> Result<Proof> {
    let proof = Proof {
        schema: SCHEMA.into(),
        statement: problem.statement.clone(),
        steps,
    };
    let json = serde_json::to_string(&proof)?;
    ensure!(json.len() < MAX_BYTES, "certificate exceeds output limit");
    replay::verify(problem, &proof)?;
    Ok(proof)
}

pub(crate) fn scan_proof(args: &crate::cli::ScanArgs, witness: u32) -> Result<(Vec<u8>, Proof)> {
    use crate::cli::{CliOutputFormat, CliTargetMode};
    ensure!(
        matches!(args.format, CliOutputFormat::Json),
        "positive proof requires --format json"
    );
    ensure!(
        matches!(args.targets, CliTargetMode::All | CliTargetMode::Returns),
        "positive proof requires return targets"
    );
    let claim = Claim {
        artifact: args.artifact.clone(),
        program: args.proof_program.unwrap_or_default(),
        circuit: args.proof_circuit.unwrap_or_default(),
        fixed: args.fixed,
        witness,
        via: Vec::new(),
        compose: true,
        degree: args.proof_degree.unwrap_or(2),
        profile: Vec::new(),
    };
    let bytes = read(&claim.artifact, 8 * MAX_BYTES, false)?;
    let problem = bind(&bytes, claim, None)?;
    Ok((bytes, create(&problem, None)?))
}

fn read_proof(path: &Path, from_scan: bool) -> Result<Proof> {
    if !from_scan {
        return serde_json::from_slice(&read(path, MAX_BYTES, true)?)
            .wrap_err("invalid certificate JSON");
    }
    // Deserialize directly: duplicates of either field (or nested proof keys)
    // must not be silently overwritten by a generic JSON value parser.
    #[derive(serde::Deserialize)]
    struct Envelope {
        schema_version: u32,
        positive_proof: Proof,
    }
    let bytes = read(path, 4 * MAX_BYTES, true)?;
    // Serde also accepts a positional array for a derived struct.
    ensure!(
        bytes.trim_ascii_start().starts_with(b"{"),
        "invalid scan evidence: expected a JSON object"
    );
    let report: Envelope = serde_json::from_slice(&bytes).wrap_err("invalid scan evidence")?;
    ensure!(
        report.schema_version == POSITIVE_SCHEMA_VERSION,
        "expected scan schema {POSITIVE_SCHEMA_VERSION}"
    );
    ensure!(
        serde_json::to_vec(&report.positive_proof)?.len() <= MAX_BYTES,
        "certificate exceeds input limit"
    );
    Ok(report.positive_proof)
}

pub(crate) fn run(args: ProofArgs) -> Result<()> {
    let output = match args.command {
        Action::Source(args) => super::equivalent::source(args)?,
        Action::Equivalent(args) => super::equivalent::run(args)?,
        Action::Reference(args) => super::local::reference(args)?,
        Action::Strong(args) => super::local::function_proof(args, false, None)?,
        Action::Coverage { args, witness } => super::local::function_proof(args, true, witness)?,
        Action::Optimize { claim, cost_index } => {
            let problem = load(claim, None)?;
            synthesis::optimize::run(&problem, cost_index)?
        }
        Action::Create {
            claim, local: true, ..
        } => super::local::run(&claim, None, false, false)?,
        Action::Verify {
            claim,
            local: true,
            from_prove,
            from_scan,
            certificate,
            ..
        } => super::local::run(&claim, Some(&certificate), from_prove, from_scan)?,
        Action::Create {
            claim,
            from_scan,
            local: false,
        } => {
            let problem = load(claim, None)?;
            serde_json::to_string(&create(&problem, from_scan)?)?
        }
        Action::Verify {
            claim,
            certificate,
            bundle,
            local: false,
            from_prove: _,
            from_scan,
        } => {
            let proof = read_proof(&certificate, from_scan)?;
            let problem = load(claim, Some(&proof))?;
            let receipt = replay::verify(&problem, &proof)?;
            if bundle {
                ensure!(
                    proof.steps.len() == 1,
                    "bundle export requires a single step"
                );
                let json = serde_json::to_string(&problem.bundle(0, &proof.steps[0]))?;
                ensure!(json.len() < MAX_BYTES, "bundle exceeds proof-check limit");
                json
            } else {
                serde_json::to_string(&receipt)?
            }
        }
    };
    println!("{output}");
    Ok(())
}
