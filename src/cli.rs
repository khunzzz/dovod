//! Command-line surface: clap argument types and their conversions to the
//! internal option enums.

use std::path::PathBuf;

use clap::{Args, Parser, Subcommand, ValueEnum};

use crate::backend::Engine;
use crate::targets::TargetMode;
use crate::translate::FixedMode;

#[derive(Debug, Parser)]
#[command(about)]
pub(crate) struct Cli {
    #[command(subcommand)]
    pub(crate) command: Command,
}

#[derive(Debug, Subcommand)]
pub(crate) enum Command {
    /// Prove return uniqueness at equal inputs, selecting proof methods automatically.
    Prove(ProveArgs),

    /// Prove targets uniquely determined, or find two witnesses that differ
    /// (SMT self-composition after propagation and local refinement).
    Scan(ScanArgs),

    /// Create or independently verify an ACIR-bound positive certificate (no SMT).
    Proof(crate::certificates::ProofArgs),

    /// Small finite models of the theory. No ACIR interpretation.
    ProofLab(crate::certificates::research::LabArgs),

    /// Verify supplied BN254 polynomial identities and their joint degree budgets. No ACIR or SMT.
    ProofCheck {
        /// JSON proof bundle, or - for stdin.
        bundle: PathBuf,
        /// Minimize the uniform budget increase over affine combinations of verified entries.
        #[arg(long)]
        combine: bool,
        /// Allow 2 MiB and 2^21 term products for v2 in two variables with exponents <=127.
        #[arg(long)]
        dense: bool,
    },

    /// Certify constant positions of 30 embedded univariate or nullary triples only.
    ProofMasks {
        /// Number of workers reconstructing polynomial coefficients.
        #[arg(long, default_value_t = 1, value_parser = clap::value_parser!(u8).range(1..=2))]
        jobs: u8,
    },

    /// Check formal inverses for the twelve embedded three-coordinate maps only.
    ProofTriples {
        /// Number of workers checking the ordered compositions.
        #[arg(long, default_value_t = 1, value_parser = clap::value_parser!(u8).range(1..=2))]
        jobs: u8,
    },

    /// Share local proof rules across 80 embedded scalar and vector controls. No input files or solver.
    ProofDag {
        /// Share the proof of the wiring; retain each instance's coefficients and child links.
        #[arg(long)]
        templates: bool,
        /// Partition local helper intermediates of this fixed corpus by function.
        #[arg(long, conflicts_with = "templates")]
        classes: bool,
        /// Reuse an adjacent root only on identical formal arguments; include expansion counts.
        #[arg(long, requires = "classes", conflicts_with = "templates")]
        reuse: bool,
        /// Number of local rule validation workers. Results are deterministic.
        #[arg(long,default_value_t=1,value_parser=clap::value_parser!(u8).range(1..=2))]
        jobs: u8,
    },

    /// Reconstruct and check only the embedded 36 positive math controls. No scan or SMT.
    ProofBatch {
        /// One sequential worker or two workers across certificates.
        #[arg(long, default_value_t=1, value_parser=clap::value_parser!(u8).range(1..=2))]
        jobs: u8,
        /// Repeat the same corpus in memory, checking equality on every pass.
        #[arg(long, default_value_t=1, value_parser=clap::value_parser!(u8).range(1..=32))]
        rounds: u8,
        /// Send elapsed kernel nanoseconds to stderr, not to the proof stream.
        #[arg(long)]
        measure: bool,
    },

    #[command(hide = true)]
    RefineCircuit(RefineCircuitArgs),
    #[command(hide = true)]
    ScanTarget(ScanTargetArgs),
    #[command(hide = true)]
    SolveWindow,
}

#[derive(Debug, Args)]
pub(crate) struct RefineCircuitArgs {
    #[command(flatten)]
    pub(crate) scan: ScanArgs,

    #[arg(long)]
    pub(crate) program_index: usize,

    #[arg(long)]
    pub(crate) circuit_index: usize,
}

#[derive(Debug, Args)]
pub(crate) struct ScanTargetArgs {
    #[command(flatten)]
    pub(crate) scan: ScanArgs,

    /// Index into the artifact's programs.
    #[arg(long)]
    pub(crate) program_index: usize,

    /// Index into the program's circuits.
    #[arg(long)]
    pub(crate) circuit_index: usize,

    /// ACIR witness index of the target.
    #[arg(long)]
    pub(crate) witness: u32,
}

#[derive(Debug, Args)]
pub(crate) struct ProveArgs {
    /// Compiled Noir JSON, not a .nr source file.
    pub(crate) artifact: PathBuf,
    /// Stages (-v), per-output decisions (-vv), timings (-vvv), proof equations (-vvvv) on stderr.
    #[arg(short, long, action = clap::ArgAction::Count)]
    pub(crate) verbose: u8,
    /// Emit compact JSON: one local step table per definition, with per-return references.
    #[arg(long)]
    pub(crate) shared: bool,
    /// Try a smaller v2 dependency dictionary with at most K literal IDs per packed return.
    #[arg(long, requires = "shared", value_name = "K", value_parser = clap::value_parser!(u8).range(0..=64))]
    pub(crate) pack_deps: Option<u8>,
    /// JSON includes available replayable certificates.
    #[arg(long, value_enum, default_value = "human")]
    pub(crate) format: CliOutputFormat,
}

#[derive(Debug, Args)]
pub(crate) struct ScanArgs {
    pub(crate) artifact: PathBuf,

    #[arg(long, value_enum, default_value = "human")]
    pub(crate) format: CliOutputFormat,

    #[arg(short, long)]
    pub(crate) verbose: bool,

    #[arg(long)]
    pub(crate) dump_smt: Option<PathBuf>,

    #[arg(long, default_value_t = 5000)]
    pub(crate) timeout: u64,

    #[arg(long, value_enum, default_value = "all-params")]
    pub(crate) fixed: CliFixedMode,

    #[arg(long, value_enum, default_value = "all")]
    pub(crate) targets: CliTargetMode,

    #[arg(long, value_enum, default_value = "cvc5")]
    pub(crate) solver: CliSolverKind,

    #[arg(long, value_enum, default_value = "ff")]
    pub(crate) theory: CliTheory,

    /// Exit with status 1 when any target is `unsafe`, 2 when any target
    /// errored. Off by default so existing scripts keep working.
    #[arg(long)]
    pub(crate) exit_code_on_finding: bool,

    /// Skip the uniqueness-refinement pass (small local SMT queries that grow
    /// the determined set before any target is solved). On by default: it is
    /// what keeps the per-target queries small on real circuits.
    #[arg(long)]
    pub(crate) no_refine: bool,

    /// Per-query budget for the refinement pass, in milliseconds. Deliberately
    /// short — a local window that does not settle quickly is not worth
    /// waiting for, since failing to prove uniqueness costs nothing but a
    /// larger query later.
    #[arg(long, default_value_t = 300)]
    pub(crate) refine_timeout: u64,

    /// Total wall-clock budget for the refinement pass, in milliseconds.
    #[arg(long, default_value_t = 15000)]
    pub(crate) refine_budget: u64,

    /// Largest neighbourhood radius the refinement pass will try.
    #[arg(long, default_value_t = 2)]
    pub(crate) refine_radius: usize,

    /// Hard wall-clock budget per target, in milliseconds. When set, each
    /// target is solved in a child process and killed if it overruns, and the
    /// target is reported `unknown`.
    ///
    /// cvc5's own `tlimit` is checked between search steps and a finite-field
    /// Groebner basis computation can run far past it, so an in-process
    /// timeout cannot be relied on for batch runs. For omitted opcodes with
    /// cvc5 NIA the default hard limit is --timeout if nonzero.
    #[arg(long)]
    pub(crate) target_timeout: Option<u64>,

    /// Skip ACIR re-checks. For targets with unsupported opcodes a SAT
    /// candidate then stays unknown; uniqueness proofs are unaffected.
    #[arg(long)]
    pub(crate) no_certify: bool,

    /// Translate and propagate, but never call the solver. Every target that
    /// propagation cannot settle is reported `unknown`. Useful for measuring
    /// how much work the propagation layer removes, and for triaging a circuit
    /// that makes the solver blow up.
    #[arg(long)]
    pub(crate) no_solve: bool,

    /// Counts and classifications only; no per-target report or evidence.
    #[arg(long, conflicts_with_all=["positive_proof","quadratic_proof","replay_composition","word_proof","carry_proof","verbose"])]
    pub(crate) summary_only: bool,
    /// Keep summary counts and replayable local, strong or coverage proofs (JSON 13).
    /// Omit per-target reports. Requires one of the three proof flags.
    #[arg(long, requires="no_solve", conflicts_with_all=["summary_only","verbose"])]
    pub(crate) proof_summary: bool,
    /// Replay local ACIR proofs for return witnesses and include the shared evidence (JSON 10).
    #[arg(long, requires="no_solve", conflicts_with_all=["summary_only","positive_proof","quadratic_proof","replay_composition","word_proof","carry_proof"])]
    pub(crate) local_proofs: bool,
    /// Include checked proofs for complete functions at equal full inputs (JSON 11).
    /// May be combined with --local-proofs to retain individual return proofs.
    #[arg(long, requires="no_solve", conflicts_with_all=["summary_only","positive_proof","quadratic_proof","replay_composition","word_proof","carry_proof"])]
    pub(crate) strong_proofs: bool,
    /// Include nonempty checked subsets of outputs and intermediates (JSON 12).
    /// Accepts --local-proofs alongside the per-function coverage.
    #[arg(long, requires="no_solve", conflicts_with_all=["strong_proofs","summary_only","positive_proof","quadratic_proof","replay_composition","word_proof","carry_proof"])]
    pub(crate) coverage_proofs: bool,

    /// Attach a checked positive ACIR certificate for one return witness (JSON 8).
    #[arg(long, value_name="WITNESS", conflicts_with_all=["quadratic_proof","replay_composition","word_proof","carry_proof"],requires_all=["no_solve","no_refine"])]
    pub(crate) positive_proof: Option<u32>,
    /// Select the program for --positive-proof (default 0).
    #[arg(long, requires = "positive_proof")]
    pub(crate) proof_program: Option<usize>,
    /// Select the circuit for --positive-proof (default 0).
    #[arg(long, requires = "positive_proof")]
    pub(crate) proof_circuit: Option<usize>,
    /// Maximum local total degree (default 2).
    #[arg(long, requires="positive_proof",value_parser=clap::value_parser!(u8).range(1..=4))]
    pub(crate) proof_degree: Option<u8>,

    /// Try a bounded degree-two identity proof for small arithmetic outputs.
    /// Opt-in: JSON schema 4 adds quadratic_proof evidence.
    #[arg(long)]
    pub(crate) quadratic_proof: bool,

    /// Reconstruct and check proofs for the fixed RND-009/024 fold controls (JSON 5).
    /// Requires --no-solve --no-refine --fixed all-params --targets all --format json.
    /// Adds evidence without replacing the original static answers.
    #[arg(long, conflicts_with = "quadratic_proof", requires_all = ["no_solve", "no_refine"])]
    pub(crate) replay_composition: bool,

    /// Exact bit tables and image multiplicities for the fixed RND-026 controls (JSON 6).
    #[arg(long, conflicts_with_all=["quadratic_proof","replay_composition"],requires_all=["no_solve","no_refine"])]
    pub(crate) word_proof: bool,

    /// Carry-aware proof for the fixed RND-027 sum and masked XOR series (JSON 7).
    #[arg(long, conflicts_with_all=["quadratic_proof","replay_composition","word_proof"],requires_all=["no_solve","no_refine"])]
    pub(crate) carry_proof: bool,

    /// Widest `RANGE` still expanded into an exact bit decomposition.
    ///
    /// Wider ranges are dropped, which is a relaxation: `verified` stays sound
    /// because the query only gains solutions, and a spurious `unsafe` is
    /// caught by the ACIR re-check and downgraded. That pairing is what makes
    /// a low budget the right default rather than a compromise — the bit
    /// decomposition is the single biggest source of solver blow-up, and with
    /// `RANGE(32)` expanded the known compiler bug in
    /// `compiler_symbolic_array_index_brillig_output` times out, while at a
    /// lower budget it is found and certified in milliseconds.
    #[arg(long, default_value_t = 16)]
    pub(crate) max_range_bits: u32,
}

#[derive(Clone, Copy, Debug, ValueEnum)]
pub(crate) enum CliOutputFormat {
    Human,
    Json,
}

#[derive(Clone, Copy, Debug, ValueEnum)]
pub(crate) enum CliFixedMode {
    Public,
    AllParams,
}

#[derive(Clone, Copy, Debug, ValueEnum)]
pub(crate) enum CliTargetMode {
    Returns,
    BrilligOutputs,
    Intermediates,
    All,
}

#[derive(Clone, Copy, Debug, ValueEnum)]
pub(crate) enum CliSolverKind {
    Cvc5,
    Z3,
}

#[derive(Clone, Copy, Debug, ValueEnum)]
pub(crate) enum CliTheory {
    Ff,
    Nia,
}

impl From<CliFixedMode> for FixedMode {
    fn from(value: CliFixedMode) -> Self {
        match value {
            CliFixedMode::Public => FixedMode::Public,
            CliFixedMode::AllParams => FixedMode::AllParams,
        }
    }
}

impl CliFixedMode {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            CliFixedMode::Public => "public",
            CliFixedMode::AllParams => "all-params",
        }
    }
}

impl From<CliTargetMode> for TargetMode {
    fn from(value: CliTargetMode) -> Self {
        match value {
            CliTargetMode::Returns => TargetMode::Returns,
            CliTargetMode::BrilligOutputs => TargetMode::BrilligOutputs,
            CliTargetMode::Intermediates => TargetMode::Intermediates,
            CliTargetMode::All => TargetMode::All,
        }
    }
}

impl CliTargetMode {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            CliTargetMode::Returns => "returns",
            CliTargetMode::BrilligOutputs => "brillig-outputs",
            CliTargetMode::Intermediates => "intermediates",
            CliTargetMode::All => "all",
        }
    }
}

impl ScanArgs {
    pub(crate) fn engine(&self) -> color_eyre::eyre::Result<Engine> {
        match (self.solver, self.theory) {
            (CliSolverKind::Cvc5, CliTheory::Ff) => Ok(Engine::Cvc5Ff),
            (CliSolverKind::Cvc5, CliTheory::Nia) => Ok(Engine::Cvc5Nia),
            (CliSolverKind::Z3, CliTheory::Nia) => Ok(Engine::Z3Nia),
            // Keep the existing CLI diagnostic even though no adapter is created.
            (CliSolverKind::Z3, CliTheory::Ff) => color_eyre::eyre::bail!(
                "invalid Picus solver/theory combination: z3 does not support finite field theory (QF_FF). Use --theory nia, or switch to --solver cvc5."
            ),
        }
    }
}

impl CliSolverKind {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            CliSolverKind::Cvc5 => "cvc5",
            CliSolverKind::Z3 => "z3",
        }
    }
}

impl CliTheory {
    pub(crate) fn as_str(self) -> &'static str {
        match self {
            CliTheory::Ff => "ff",
            CliTheory::Nia => "nia",
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn solver_theory_matrix_preserves_cli_contract() {
        for (solver, theory, expected) in [
            ("cvc5", "ff", Some(Engine::Cvc5Ff)),
            ("cvc5", "nia", Some(Engine::Cvc5Nia)),
            ("z3", "nia", Some(Engine::Z3Nia)),
            ("z3", "ff", None),
        ] {
            let Command::Scan(args) = Cli::try_parse_from([
                "dovod", "scan", "sum.json", "--solver", solver, "--theory", theory,
            ])
            .unwrap()
            .command
            else {
                unreachable!()
            };
            match expected {
                Some(engine) => assert_eq!(args.engine().unwrap(), engine),
                None => assert_eq!(
                    args.engine().unwrap_err().to_string(),
                    "invalid Picus solver/theory combination: z3 does not support finite field theory (QF_FF). Use --theory nia, or switch to --solver cvc5."
                ),
            }
        }
    }
}
