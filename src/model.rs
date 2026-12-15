//! Solver-independent representation of a DOVOD query over the ACIR field.
//! Signal 0 is the unit; the two copies share the names of fixed inputs.
use std::collections::{BTreeSet, HashMap};

use num_bigint::BigUint;

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct Term {
    pub(crate) coeff: BigUint,
    pub(crate) var: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) struct ProductTerm {
    pub(crate) coeff: BigUint,
    pub(crate) var_a: String,
    pub(crate) var_b: String,
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub(crate) enum Constraint {
    /// The sum of the terms equals zero.
    Linear(Vec<Term>),
    /// The sum of products equals the linear sum.
    NonLinear {
        lhs_terms: Vec<ProductTerm>,
        rhs_terms: Vec<Term>,
    },
    Or(Vec<Constraint>),
    VarEq(String, BigUint),
    VarNeq(String, String),
}

/// A single use of a translated slice. The sets belong to the circuit;
/// the adapter can consume the terms without cloning their names or coefficients.
/// Exactness belongs to the caller, not the SMT engine.
pub(crate) struct Query<'a> {
    pub(crate) n_wires: usize,
    pub(crate) inputs: &'a BTreeSet<usize>,
    pub(crate) known: &'a BTreeSet<usize>,
    pub(crate) target: usize,
    pub(crate) orig: Vec<Constraint>,
    pub(crate) alt: Vec<Constraint>,
}

/// A raw mathematical answer, never a verdict about the original circuit.
#[derive(Debug, PartialEq, Eq)]
pub(crate) enum Answer {
    Sat(HashMap<String, BigUint>),
    Unsat,
    Unknown,
}
