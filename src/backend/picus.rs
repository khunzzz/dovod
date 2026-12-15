//! The only place where DOVOD constructs Picus types. Conversion is structural:
//! no sorting, simplification or arithmetic, including inside disjunctions.
use std::path::Path;

use color_eyre::eyre::{Context, Result, eyre};
use picus_smt::{
    SolverKind, Theory,
    backends::SolverResult,
    create_backend,
    query::{IRConstraint, IRProductTerm, IRTerm, UniquenessQuery},
};

use super::{Backend, Engine};
use crate::model::{Answer, Constraint, ProductTerm, Query, Term};

pub(super) struct Picus<'a> {
    pub(super) engine: Engine,
    pub(super) dump: Option<&'a Path>,
}

impl Backend for Picus<'_> {
    fn solve(&self, query: Query<'_>, timeout_ms: u64) -> Result<Answer> {
        let (solver, theory) = match self.engine {
            Engine::Cvc5Ff => (SolverKind::Cvc5, Theory::Ff),
            Engine::Cvc5Nia => (SolverKind::Cvc5, Theory::Nia),
            Engine::Z3Nia => (SolverKind::Z3, Theory::Nia),
        };
        let query = UniquenessQuery::from(query);
        let mut backend = create_backend(solver, theory)
            .map_err(|message| eyre!("failed to create Picus backend: {message}"))?
            .ok_or_else(|| eyre!("Picus backend creation returned no solver"))?;
        if let Some(path) = self.dump {
            std::fs::write(path, backend.dump_smt(&query))
                .wrap_err_with(|| format!("failed to write SMT dump {}", path.display()))?;
        }
        let result = backend
            .solve(&query, timeout_ms)
            .map_err(|error| eyre!("Picus solver failed: {error}"))?;
        Ok(match result {
            SolverResult::Sat(values) => Answer::Sat(values),
            SolverResult::Unsat => Answer::Unsat,
            SolverResult::Unknown => Answer::Unknown,
        })
    }
}

impl From<Query<'_>> for UniquenessQuery {
    fn from(query: Query<'_>) -> Self {
        Self {
            prime: crate::field::field_modulus(),
            n_wires: query.n_wires,
            input_indices: query.inputs.iter().copied().collect(),
            known_signals: query.known.iter().copied().collect(),
            orig_constraints: query.orig.into_iter().map(Into::into).collect(),
            alt_constraints: query.alt.into_iter().map(Into::into).collect(),
            constants: Vec::new(),
            target_signal: query.target,
        }
    }
}

impl From<Constraint> for IRConstraint {
    fn from(value: Constraint) -> Self {
        match value {
            Constraint::Linear(terms) => Self::Linear(terms.into_iter().map(Into::into).collect()),
            Constraint::NonLinear {
                lhs_terms,
                rhs_terms,
            } => Self::NonLinear {
                lhs_terms: lhs_terms.into_iter().map(Into::into).collect(),
                rhs_terms: rhs_terms.into_iter().map(Into::into).collect(),
            },
            Constraint::Or(terms) => Self::Or(terms.into_iter().map(Into::into).collect()),
            Constraint::VarEq(name, value) => Self::VarEq(name, value),
            Constraint::VarNeq(a, b) => Self::VarNeq(a, b),
        }
    }
}

impl From<Term> for IRTerm {
    fn from(Term { coeff, var }: Term) -> Self {
        Self { coeff, var }
    }
}

impl From<ProductTerm> for IRProductTerm {
    fn from(term: ProductTerm) -> Self {
        Self {
            coeff: term.coeff,
            var_a: term.var_a,
            var_b: term.var_b,
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;

    #[test]
    fn lowering_preserves_both_copies_and_nested_constraints() {
        let prime = crate::field::field_modulus();
        let coefficient = &prime - 1u8;
        let query = Query {
            n_wires: 5,
            inputs: &BTreeSet::from([0, 1]),
            known: &BTreeSet::from([2, 3]),
            target: 4,
            orig: vec![Constraint::NonLinear {
                lhs_terms: vec![ProductTerm {
                    coeff: coefficient.clone(),
                    var_a: "x1".into(),
                    var_b: "x2".into(),
                }],
                rhs_terms: vec![Term {
                    coeff: 3u8.into(),
                    var: "x4".into(),
                }],
            }],
            alt: vec![Constraint::Or(vec![
                Constraint::VarNeq("x3".into(), "y3".into()),
                Constraint::VarEq("y4".into(), 7u8.into()),
            ])],
        };
        let q = UniquenessQuery::from(query);
        assert_eq!(q.prime, prime);
        assert_eq!((q.n_wires, q.target_signal), (5, 4));
        assert_eq!(q.input_indices, [0, 1].into());
        assert_eq!(q.known_signals, [2, 3].into());
        assert!(q.constants.is_empty());
        let [
            IRConstraint::NonLinear {
                lhs_terms,
                rhs_terms,
            },
        ] = q.orig_constraints.as_slice()
        else {
            panic!("changed product")
        };
        let [p] = lhs_terms.as_slice() else {
            panic!("changed product length")
        };
        assert_eq!(p.coeff, coefficient);
        assert_eq!((p.var_a.as_str(), p.var_b.as_str()), ("x1", "x2"));
        let [t] = rhs_terms.as_slice() else {
            panic!("changed linear sum")
        };
        assert_eq!(t.var, "x4");
        assert_eq!(t.coeff, 3u8.into());
        let [IRConstraint::Or(items)] = q.alt_constraints.as_slice() else {
            panic!("changed disjunction")
        };
        assert!(
            matches!(items.as_slice(),[IRConstraint::VarNeq(a,b), IRConstraint::VarEq(c,k)]
            if a=="x3" && b=="y3" && c=="y4" && *k==7u8.into())
        );
    }
}
