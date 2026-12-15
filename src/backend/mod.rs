//! Solver selection and the shared query boundary. No CLI or report types.
use std::path::Path;

use color_eyre::eyre::Result;

use crate::model::{Answer, Query};

mod cvc5_window;
mod picus;

#[cfg(test)]
mod tests;

// CoCoA has process-global state shared by direct and Picus-mediated FF calls.
#[cfg(test)]
static CVC5: std::sync::Mutex<()> = std::sync::Mutex::new(());

pub(crate) use cvc5_window::serve_one as solve_window;

pub(crate) trait Backend {
    fn solve(&self, query: Query<'_>, timeout_ms: u64) -> Result<Answer>;
}

/// Only configurations supported by the current build are representable.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Engine {
    Cvc5Ff,
    Cvc5Nia,
    Z3Nia,
}

impl Engine {
    /// Full queries require model extraction and optionally an SMT dump.
    pub(crate) fn target(self, dump: Option<&Path>) -> impl Backend + '_ {
        picus::Picus { engine: self, dump }
    }

    /// Native finite-field windows are proof-only. Never use this adapter
    /// for a full target, which can require a satisfying assignment.
    pub(crate) fn window(self) -> &'static dyn Backend {
        use picus::Picus;
        match self {
            Self::Cvc5Ff => &cvc5_window::Isolated,
            Self::Cvc5Nia => &Picus {
                engine: Self::Cvc5Nia,
                dump: None,
            },
            Self::Z3Nia => &Picus {
                engine: Self::Z3Nia,
                dump: None,
            },
        }
    }
}
