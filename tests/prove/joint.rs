use super::*;
use sha2::{Digest, Sha256};

// c1 returns (x+t², t+offset); t is local to this invocation.
fn pair(offset: F) -> Circuit<F> {
    let one = F::one();
    let mut u = Expression::default();
    u.push_addition_term(one, W(1));
    u.push_addition_term(-one, W(0));
    u.push_multiplication_term(-one, W(3), W(3));
    let mut v = Expression {
        q_c: -offset,
        ..Default::default()
    };
    v.push_addition_term(one, W(2));
    v.push_addition_term(-one, W(3));
    circuit(vec![Opcode::AssertZero(u), Opcode::AssertZero(v)], &[1, 2])
}

fn difference(v: u32) -> Opcode<F> {
    let mut e = Expression::default();
    e.push_addition_term(F::one(), W(1));
    e.push_addition_term(-F::one(), W(2));
    e.push_multiplication_term(F::one(), W(v), W(v));
    Opcode::AssertZero(e)
}

fn check(functions: Vec<Circuit<F>>, sources: Value, valid: bool) {
    with_input(artifact(functions), |file| {
        let args = ["--local", "--witness", "1"];
        let result = std::process::Command::new(super::super::BIN)
            .args(["proof", "create", file])
            .args(args)
            .output()
            .unwrap();
        assert_eq!(result.status.success(), valid, "{result:?}");
        let hash =
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
        let mut p = json!({"schema":"dovod-local-bn254-v4","artifact_sha256":format!("{hash:064x}"),
            "program":0,"circuit":0,"fixed":"all-params","witness":1,"steps":[{"joint":sources}]});
        assert_eq!(replay(file, &p, &args), valid, "{p}");
        if !valid {
            return;
        }
        let made: Value = serde_json::from_slice(&result.stdout).unwrap();
        assert!(replay(file, &made, &args));
        for change in [
            json!([]),
            json!([0]),
            json!([0, 5]),
            json!([0, 0, 0, 0, 0]),
            json!([1]),
        ] {
            let mut bad = p.clone();
            bad["steps"][0]["joint"][0][0] = change;
            assert!(!replay(file, &bad, &args), "{bad}");
        }
        let mut bad = p.clone();
        bad["steps"][0]["joint"][0][1] = json!("2");
        assert!(!replay(file, &bad, &args));
        p["fixed"] = json!("public");
        assert!(!replay(
            file,
            &p,
            &["--local", "--witness", "1", "--fixed", "public"]
        ));
    });
}

#[test]
fn joint_outputs_require_the_same_call_and_an_exact_copy() {
    let ordinary = call(1, 0, &[2, 3]);
    let root = circuit(vec![ordinary.clone(), difference(3)], &[1]);
    let steps = json!([[[0, 0], "1"], [[1], "1"]]);
    check(vec![root.clone(), pair(F::zero())], steps.clone(), true);
    // With offset one, u-v² = x-2t-1. Equal differences do not
    // authorize substitution of factors in a product.
    check(vec![root, pair(F::one())], steps.clone(), false);
    let cross = circuit(vec![ordinary, call(1, 0, &[4, 5]), difference(5)], &[1]);
    check(
        vec![cross, pair(F::zero())],
        json!([[[0, 0], "1"], [[2], "1"]]),
        false,
    );
    // Reversing the return lanes changes the expression.
    let reversed = circuit(vec![call(1, 0, &[3, 2]), difference(3)], &[1]);
    check(vec![reversed, pair(F::zero())], steps, false);
}

#[test]
fn joint_activation_and_arguments_are_bound_to_the_claim() {
    for (gate, arg, valid) in [(0, 0, true), (7, 0, false), (0, 7, false)] {
        let mut op = call(1, arg, &[2, 3]);
        if let Opcode::Call { predicate, .. } = &mut op {
            *predicate = Expression::default();
            predicate.push_addition_term(F::one(), W(gate));
        }
        check(
            vec![circuit(vec![op, difference(3)], &[1]), pair(F::zero())],
            json!([[[0, 0], "1"], [[1], "1"]]),
            valid,
        );
    }
    check(
        vec![
            circuit(vec![call(1, 7, &[2, 3]), difference(3)], &[1]),
            pair(F::zero()),
        ],
        json!([[[0, 0], "1"], [[1], "1"]]),
        false,
    );
}

#[test]
fn nested_joint_paths_replay_without_claiming_each_return() {
    let mut first = Expression::default();
    first.push_addition_term(F::one(), W(1));
    first.push_addition_term(-F::one(), W(3));
    let mut second = Expression::default();
    second.push_addition_term(F::one(), W(2));
    second.push_addition_term(-F::one(), W(4));
    let wrapper = circuit(
        vec![
            call(2, 0, &[3, 4]),
            Opcode::AssertZero(first),
            Opcode::AssertZero(second),
        ],
        &[1, 2],
    );
    let root = circuit(vec![call(1, 0, &[2, 3]), difference(3)], &[1]);
    check(
        vec![root.clone(), wrapper.clone(), pair(F::zero())],
        json!([[[0, 0, 0], "1"], [[0, 1], "1"], [[1], "1"]]),
        true,
    );
    with_input(artifact(vec![root, wrapper, pair(F::zero())]), |file| {
        let result = prove(file, &["--shared", "--pack-deps", "0", "-vvvv"]);
        let mut report: Value = serde_json::from_slice(&result.stdout).unwrap();
        assert_eq!(report["outputs"][0]["method"], "local");
        assert_eq!(report["verified"], 1);
        assert_eq!(report["total"], 5);
        assert!(String::from_utf8_lossy(&result.stderr).contains("[joint]"));
        let args = ["--local", "--witness", "1", "--from-prove"];
        assert!(replay(file, &report, &args));
        report["nodes"][0][2][0]["joint"][0][0] = json!([0, 0, 1]);
        assert!(!replay(file, &report, &args));
    });
}

#[test]
fn inactive_calls_do_not_export_nonzero_constants() {
    // At gate=0, w2=0 and w3=1. The target (w2-w3)*w4 may vary.
    // The two constant equations are identical only on an active call.
    let constant = |w| {
        let mut e = Expression {
            q_c: -F::one(),
            ..Default::default()
        };
        e.push_addition_term(F::one(), W(w));
        Opcode::AssertZero(e)
    };
    let mut op = call(1, 0, &[2]);
    if let Opcode::Call { predicate, .. } = &mut op {
        *predicate = Expression::default();
        predicate.push_addition_term(F::one(), W(0));
    }
    let mut row = Expression::default();
    row.push_addition_term(F::one(), W(1));
    row.push_multiplication_term(-F::one(), W(2), W(4));
    row.push_multiplication_term(F::one(), W(3), W(4));
    check(
        vec![
            circuit(vec![op, constant(3), Opcode::AssertZero(row)], &[1]),
            circuit(vec![constant(1)], &[1]),
        ],
        json!([[[2], "1"]]),
        false,
    );
}

#[test]
fn compiled_cubic_pair_replays_and_requires_the_inner_equation() {
    let f = "examples/certificates/joint_call.json";
    let args = ["--local", "--witness", "1"];
    let result = std::process::Command::new(super::super::BIN)
        .args(["proof", "create", f])
        .args(args)
        .output()
        .unwrap();
    assert!(result.status.success(), "{result:?}");
    let proof: Value = serde_json::from_slice(&result.stdout).unwrap();
    assert!(replay(f, &proof, &args));
    assert!(proof["steps"][0]["joint"].is_array());
    let a: Value = serde_json::from_str(&std::fs::read_to_string(f).unwrap()).unwrap();
    let mut p = Program::<F>::deserialize_program(
        &STANDARD.decode(a["bytecode"].as_str().unwrap()).unwrap(),
    )
    .unwrap();
    // The same square occurs on both sides. A one-unit translation
    // of just the callee square would leave the free linear term t.
    let square = p.functions[1]
        .opcodes
        .iter_mut()
        .find_map(|op| match op {
            Opcode::AssertZero(e) if e.mul_terms.iter().any(|(_, x, y)| x == y) => Some(e),
            _ => None,
        })
        .unwrap();
    square.q_c += F::one();
    with_input(artifact(p.functions), |file| {
        let mut bad = proof.clone();
        let hash =
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
        bad["artifact_sha256"] = json!(format!("{hash:064x}"));
        assert!(!replay(file, &bad, &args));
    });
}

#[test]
fn joint_distributivity_preserves_constants_and_coefficients() {
    fn row(linear: &[(i32, u32)], products: &[(i32, u32, u32)], constant: i32) -> Opcode<F> {
        let scalar = |i: i32| {
            if i < 0 {
                -F::from(i.unsigned_abs())
            } else {
                F::from(i as u32)
            }
        };
        let mut e = Expression {
            q_c: scalar(constant),
            ..Default::default()
        };
        for &(k, w) in linear {
            e.push_addition_term(scalar(k), W(w));
        }
        for &(k, x, y) in products {
            e.push_multiplication_term(scalar(k), W(x), W(y));
        }
        Opcode::AssertZero(e)
    }
    // The pair is (x + (x*t + t² + 7)*t, t). The caller computes
    // (x+t)*t+7 first. A change to either the constant or x*t breaks it.
    for (coefficient, constant, valid) in [(1, 7, true), (2, 7, false), (1, 8, false)] {
        let child = circuit(
            vec![
                row(&[(1, 5)], &[(-coefficient, 0, 3)], 0),
                row(&[(1, 6)], &[(-1, 3, 3)], 0),
                row(&[(1, 4), (-1, 5), (-1, 6)], &[], -constant),
                row(&[(1, 1), (-1, 0)], &[(-1, 4, 3)], 0),
                row(&[(1, 2), (-1, 3)], &[], 0),
            ],
            &[1, 2],
        );
        let caller = circuit(
            vec![
                call(1, 0, &[2, 3]),
                row(&[(1, 4), (-1, 0), (-1, 3)], &[], 0),
                row(&[(1, 5)], &[(-1, 4, 3)], -7),
                row(&[(1, 1), (-1, 2)], &[(1, 5, 3)], 0),
            ],
            &[1],
        );
        check(
            vec![caller, child],
            json!([[[0, 3], "1"], [[3], "1"]]),
            valid,
        );
    }
}
