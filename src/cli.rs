//! Command-line surface: clap argument types and their conversions to the
//! internal option enums.

use std::path::PathBuf;

use clap::{Args, Parser, Subcommand, ValueEnum};
use picus_smt::{SolverKind, Theory};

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
    /// Prove targets uniquely determined, or find two witnesses that differ
    /// (SMT self-composition after propagation and local refinement).
    Scan(ScanArgs),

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
    /// timeout cannot be relied on for batch runs.
    #[arg(long)]
    pub(crate) target_timeout: Option<u64>,

    /// Skip the ACIR re-check of reported divergences. On by default: a
    /// finding that survives it cannot be an artefact of a translation bug.
    #[arg(long)]
    pub(crate) no_certify: bool,

    /// Translate and propagate, but never call the solver. Every target that
    /// propagation cannot settle is reported `unknown`. Useful for measuring
    /// how much work the propagation layer removes, and for triaging a circuit
    /// that makes the solver blow up.
    #[arg(long)]
    pub(crate) no_solve: bool,

    /// Try a bounded degree-two identity proof for small arithmetic outputs.
    /// Opt-in: JSON schema 4 adds quadratic_proof evidence.
    #[arg(long)]
    pub(crate) quadratic_proof: bool,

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

impl From<CliSolverKind> for SolverKind {
    fn from(value: CliSolverKind) -> Self {
        match value {
            CliSolverKind::Cvc5 => SolverKind::Cvc5,
            CliSolverKind::Z3 => SolverKind::Z3,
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

impl From<CliTheory> for Theory {
    fn from(value: CliTheory) -> Self {
        match value {
            CliTheory::Ff => Theory::Ff,
            CliTheory::Nia => Theory::Nia,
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
