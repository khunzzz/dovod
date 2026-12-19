//! Small, explicit models. None of these types can certify a BN254 artifact.
mod binary;
mod conflict;
mod dictionary;
mod grid;
mod joint;
pub(super) use joint::dictionary_mask;
mod leaf;
mod observe;
mod paths;
mod portfolio;
mod prime;
mod projection;
mod rank;
mod separator;
mod structure;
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
    /// Joint path covers and conditional model budgets (not ACIR verdicts).
    Joint { file: PathBuf },
    /// Simultaneous weighted optima in explicit families and small formal systems.
    Portfolio { file: PathBuf },
    /// Product widths, grid transfers, profile conflicts and symbolic windows.
    Conflict { file: PathBuf },
    /// Finite F2 separator tests, projection costs and two-visit controls.
    Separator { file: PathBuf },
    /// Minimum subset preserving query spans at every budget for supplied weights.
    Dictionary { file: PathBuf },
    /// Monomial cut trees, literal-block degree and width lower bounds.
    Structure { file: PathBuf },
    /// Exact path envelopes, minimum covers, lower hulls and chord witnesses.
    Paths { file: PathBuf },
    /// Observable spaces, degree spectra and small joint functions (finite tables only).
    Observe { file: PathBuf },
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
        Action::Joint { file } => joint::evaluate(&super::command::read(&file, 65_536, true)?)?,
        Action::Portfolio { file } => {
            portfolio::evaluate(&super::command::read(&file, 65_536, true)?)?
        }
        Action::Conflict { file } => {
            conflict::evaluate(&super::command::read(&file, 65_536, true)?)?
        }
        Action::Separator { file } => {
            separator::evaluate(&super::command::read(&file, 65_536, true)?)?
        }
        Action::Dictionary { file } => {
            dictionary::evaluate(&super::command::read(&file, 65_536, true)?)?
        }
        Action::Structure { file } => {
            structure::evaluate(&super::command::read(&file, 65_536, true)?)?
        }
        Action::Paths { file } => paths::evaluate(&super::command::read(&file, 65_536, true)?)?,
        Action::Observe { file } => observe::evaluate(&super::command::read(&file, 65_536, true)?)?,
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
