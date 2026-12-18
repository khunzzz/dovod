#![forbid(unsafe_code)]

//! Formal determinism analysis for Noir ACIR circuits.
//!
//! - `translate`: ACIR to the constraints in `model`.
//! - `analysis`: target and refinement policy, independent of solver libraries.
//! - `backend`: adapters for Picus and isolated cvc5 windows.
//! - `certify` + `concrete`: independent validation against ACIR.
//! - `certificates`: positive arithmetic proofs bound to the original artifact.
//! - `scan`: CLI orchestration and isolated workers.

mod analysis;
mod artifact;
mod backend;
mod certificates;
mod certify;
mod cli;
mod concrete;
mod debug_info;
mod field;
mod model;
mod positive_replay;
mod report;
mod scan;
mod targets;
mod translate;
mod weighted;

use clap::Parser;
use color_eyre::eyre::Result;

use cli::{Cli, Command};

pub fn run() -> Result<()> {
    color_eyre::install()?;

    let cli = Cli::parse();
    match cli.command {
        Command::Prove(args) => certificates::auto::run(args),
        Command::Scan(args) => scan::scan(args),
        Command::Proof(args) => certificates::run(args),
        Command::ProofLab(args) => certificates::research::run(args),
        Command::ProofCheck {
            bundle,
            combine,
            dense,
        } => weighted::run(&bundle, combine, dense),
        Command::ProofMasks { jobs } => positive_replay::masks::run(jobs),
        Command::ProofTriples { jobs } => positive_replay::triples::run(jobs),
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
        Command::SolveWindow => backend::solve_window(),
    }
}
