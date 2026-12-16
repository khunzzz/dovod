//! Fixed field equalities, exercised directly through the production adapters.
//! The experiment selects one test per fresh process. No benchmark-only CLI.
use std::collections::BTreeSet;
use std::time::Instant;

use crate::backend::{Backend, CVC5, Engine};
use crate::field::field_modulus;
use crate::model::{Answer, Constraint, ProductTerm, Query, Term};

#[derive(Clone, Copy, Debug)]
enum Case {
    Linear,
    Wrap,
    Square,
    SquareVsZero,
}

fn term(var: &str, coeff: impl Into<num_bigint::BigUint>) -> Term {
    Term {
        var: var.into(),
        coeff: coeff.into(),
    }
}

fn run(case: Case, engine: Engine) {
    let _guard = CVC5.lock().unwrap_or_else(|e| e.into_inner());
    let minus_one = field_modulus() - 1u8;
    let input = Constraint::VarEq("x1".into(), minus_one.clone());
    let (orig, rhs) = match case {
        // 3t = 21, with a unique solution because 3 is invertible.
        Case::Linear => (
            vec![Constraint::Linear(vec![
                term("x2", 3u8),
                term("x0", field_modulus() - 21u8),
            ])],
            7u8,
        ),
        // x1 + 1 - t = 0 with x1 = p-1.
        Case::Wrap => (
            vec![
                input,
                Constraint::Linear(vec![
                    term("x1", 1u8),
                    term("x0", 1u8),
                    term("x2", minus_one),
                ]),
            ],
            0,
        ),
        Case::Square | Case::SquareVsZero => (
            vec![
                input,
                Constraint::NonLinear {
                    lhs_terms: vec![ProductTerm {
                        coeff: 1u8.into(),
                        var_a: "x1".into(),
                        var_b: "x1".into(),
                    }],
                    rhs_terms: vec![term("x2", 1u8)],
                },
            ],
            u8::from(matches!(case, Case::Square)),
        ),
    };
    let query = Query {
        n_wires: 3,
        inputs: &BTreeSet::from([0, 1]),
        known: &BTreeSet::new(),
        target: 2,
        orig,
        alt: vec![Constraint::VarEq("y2".into(), rhs.into())],
    };
    let backend = engine.target(None);
    let start = Instant::now();
    let reply = backend.solve(query, 5000);
    let ns = start.elapsed().as_nanos();
    let (status, values) = match (case, reply.unwrap()) {
        (Case::SquareVsZero, Answer::Sat(values)) => {
            let pair = [values["x2"].to_string(), values["y2"].to_string()];
            assert_eq!(pair, ["1", "0"]);
            ("sat", Vec::from(pair))
        }
        (Case::Linear | Case::Wrap | Case::Square, Answer::Unsat) => ("unsat", vec![]),
        (_, other) => panic!("{engine:?} {case:?}: unexpected {other:?}"),
    };
    let receipt = serde_json::json!({
        "engine": format!("{engine:?}"),
        "case": format!("{case:?}"),
        "status": status,
        "values": values,
        "solve_ns": ns,
    });
    println!("DOVOD_MATH {receipt}");
}

macro_rules! matrix {
    ($module:ident, $case:ident) => {
        mod $module {
            use super::*;
            #[test]
            fn via_cvc5_ff() {
                run(Case::$case, Engine::Cvc5Ff);
            }
            #[test]
            fn via_cvc5_nia() {
                run(Case::$case, Engine::Cvc5Nia);
            }
            #[test]
            fn via_z3_nia() {
                run(Case::$case, Engine::Z3Nia);
            }
        }
    };
}

matrix!(linear, Linear);
matrix!(wrap, Wrap);
matrix!(square, Square);
matrix!(square_vs_zero, SquareVsZero);
