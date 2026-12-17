//! Small, explicit models. None of these types can certify a BN254 artifact.
mod binary;
mod grid;
mod leaf;
mod prime;
mod projection;
mod rank;
mod uniform;

use clap::{Args, Subcommand};
use color_eyre::eyre::{Result, eyre};
use serde::Deserialize;
use std::path::PathBuf;

#[derive(Args, Debug)]
pub(crate) struct LabArgs {
    #[command(subcommand)]
    action: Action,
}

#[derive(Subcommand, Debug)]
enum Action {
    /// Exact joint filters and single deletions on a full three-dimensional prime grid.
    Grid { file: PathBuf },
    /// Compare two external polynomial spaces on a small F2 cube at one budget.
    Project { file: PathBuf },
    /// Compare the fixed integer example before and after its field-independent extension.
    Uniform,
    /// Minimum coordinate fixation for bounded multilinear F2 rows.
    Leaf { file: PathBuf },
    /// Replay the nine-profile F2 rank-gap family for one or two copies.
    Rank { copies: u32 },
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Leaf {
    variables: u32,
    rows: Vec<Vec<u64>>,
}

pub(crate) fn run(args: LabArgs) -> Result<()> {
    let report = match args.action {
        Action::Grid { file } => grid::evaluate(&super::command::read(&file, 65_536, true)?)?,
        Action::Project { file } => {
            projection::evaluate(&super::command::read(&file, 65_536, true)?)?
        }
        Action::Uniform => uniform::evaluate()?,
        Action::Leaf { file } => {
            let input: Leaf = serde_json::from_slice(&super::command::read(&file, 65_536, true)?)?;
            leaf::evaluate(input.variables, input.rows).map_err(|e| eyre!(e))?
        }
        Action::Rank { copies } => rank::evaluate(copies).map_err(|e| eyre!(e))?,
    };
    println!("{report}");
    Ok(())
}
