//! Query policy. Adapters decide formulas; only this layer interprets a slice.
mod refine;
mod target;

pub(crate) use refine::{RefinementStats, refine};
pub(crate) use target::{SolverOptions, solve_target};
