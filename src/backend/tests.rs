mod arithmetic;

use super::*;
use crate::model::{Constraint, Term};
use std::collections::BTreeSet;

#[test]
fn target_engines_agree_on_a_linear_identity() {
    let _guard = CVC5.lock().unwrap_or_else(|poisoned| poisoned.into_inner());
    let inputs = BTreeSet::from([0, 1]);
    let known = BTreeSet::new();
    // Both copies compute the same function t = 3x of a shared x.
    let copy = |name: &str| {
        Constraint::Linear(vec![
            Term {
                coeff: 1u8.into(),
                var: name.into(),
            },
            Term {
                coeff: crate::field::field_modulus() - 3u8,
                var: "x1".into(),
            },
        ])
    };
    for engine in [Engine::Cvc5Ff, Engine::Cvc5Nia, Engine::Z3Nia] {
        let query = Query {
            n_wires: 3,
            inputs: &inputs,
            known: &known,
            target: 2,
            orig: vec![copy("x2")],
            alt: vec![copy("y2")],
        };
        let reply = engine.target(None).solve(query, 5000).unwrap();
        assert_eq!(reply, Answer::Unsat, "{engine:?}");
    }
}
