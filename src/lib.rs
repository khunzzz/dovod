#![forbid(unsafe_code)]

//! Detect non-determinism in Noir ACIR circuits.
//!
//! - `translate` + `solver` + `refine`: the static path. ACIR is translated to
//!   Picus IR and a self-composition query decides whether a target can take
//!   two values (see `docs/SOUNDNESS.md`).
//! - `certify` + `concrete`: independent validation against ACIR.
//! - `scan`: CLI orchestration and isolated workers.

mod artifact;
mod certify;
mod cli;
mod concrete;
mod debug_info;
mod field;
mod positive_replay;
mod refine;
mod report;
mod scan;
mod solver;
mod targets;
mod translate;

use clap::Parser;
use color_eyre::eyre::Result;

use cli::{Cli, Command};

pub fn run() -> Result<()> {
    color_eyre::install()?;

    let cli = Cli::parse();
    match cli.command {
        Command::Scan(args) => scan::scan(args),
        Command::ProofMasks { jobs } => positive_replay::masks::run(jobs),
        Command::ProofTriples { jobs } => positive_replay::triples::run(jobs),
        Command::Graph(args) => positive_replay::dag::graph::run(args),
        Command::ProofDag {
            jobs,
            templates,
            classes,
            reuse,
        } => positive_replay::dag::run(jobs, templates, classes, reuse),
        Command::ProofBatch {
            jobs,
            rounds,
            measure,
        } => positive_replay::batch::run(jobs, rounds, measure),
        Command::ScanTarget(args) => scan::scan_one_target(args),
        Command::RefineCircuit(args) => scan::refine_one_circuit(args),
        Command::SolveWindow => refine::solve_window(),
    }
}
