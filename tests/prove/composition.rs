use super::{prove, replay, with_input};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode, Program, PublicInputs, opcodes::AcirFunctionId},
    native_types::{Expression, Witness as W},
};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde_json::{Value, json};

fn circuit(ops: Vec<Opcode<F>>, outputs: &[u32]) -> Circuit<F> {
    Circuit {
        private_parameters: [W(0)].into(),
        return_values: PublicInputs(outputs.iter().copied().map(W).collect()),
        opcodes: ops,
        ..Default::default()
    }
}
fn add(x: u32, y: u32) -> Opcode<F> {
    let mut e = Expression {
        q_c: F::one(),
        ..Default::default()
    };
    e.push_addition_term(F::one(), W(x));
    e.push_addition_term(-F::one(), W(y));
    Opcode::AssertZero(e)
}
fn call(id: usize, input: u32, out: &[u32]) -> Opcode<F> {
    Opcode::Call {
        id: AcirFunctionId::new(id as u32),
        inputs: vec![W(input)],
        outputs: out.iter().copied().map(W).collect(),
        predicate: Expression {
            q_c: F::one(),
            ..Default::default()
        },
    }
}
fn artifact(functions: Vec<Circuit<F>>) -> Value {
    let p = Program {
        functions,
        unconstrained_functions: vec![],
    };
    json!({"bytecode":STANDARD.encode(Program::serialize_program(&p))})
}
#[test]
fn shared_prefix_once() {
    with_input(
        artifact(vec![circuit(
            vec![add(0, 2), add(2, 1), add(1, 3)],
            &[0, 1, 2, 3],
        )]),
        |f| {
            let r = prove(f, &["-vvvv", "--format", "json"]);
            assert!(r.status.success());
            let log = String::from_utf8(r.stderr).unwrap();
            assert_eq!(log.matches("[equation]").count(), 3, "{log}");
            let v: Value = serde_json::from_slice(&r.stdout).unwrap();
            for (i, len) in [0, 2, 1, 3].into_iter().enumerate() {
                let p = &v["outputs"][i]["proof"];
                assert_eq!(p["steps"].as_array().unwrap().len(), len);
                assert!(replay(f, p, &["--witness", &i.to_string(), "--local"]));
            }
        },
    );
}
#[test]
fn compose_nested_calls() {
    let a = artifact(vec![
        circuit(vec![call(2, 0, &[1]), call(2, 1, &[2]), add(2, 3)], &[3]),
        circuit(vec![add(0, 1)], &[1]),
        circuit(vec![call(1, 0, &[1])], &[1]),
    ]);
    with_input(a, |f| {
        let r = prove(f, &["--format", "json", "-vvvv"]);
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let v: Value = serde_json::from_slice(&r.stdout).unwrap();
        let p = &v["outputs"][0]["proof"];
        assert_eq!(p["witness"], 3);
        assert_eq!(p["dependencies"].as_array().unwrap().len(), 2);
        let args = ["--local", "--witness", "3"];
        assert!(replay(f, p, &args));
        let mut bad = p.clone();
        bad["dependencies"][0][1] = json!([]);
        assert!(!replay(f, &bad, &args));
        bad = p.clone();
        bad["dependencies"].as_array_mut().unwrap().reverse();
        assert!(!replay(f, &bad, &args));
        assert!(!replay(
            f,
            p,
            &["--local", "--witness", "3", "--fixed", "public"]
        ));
    });
}

#[test]
fn only_proved_return_lanes_at_equal_arguments() {
    let a = artifact(vec![
        circuit(vec![call(1, 0, &[5, 3])], &[3, 5]),
        circuit(vec![add(0, 1)], &[1, 2]),
    ]);
    with_input(a, |f| {
        let r = prove(f, &["--format", "json"]);
        assert_eq!(r.status.code(), Some(2));
        let v: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert_eq!(v["outputs"][0]["status"], "unknown");
        let p = &v["outputs"][1]["proof"];
        assert_eq!(p["witness"], 5);
        assert!(replay(f, p, &["--local", "--witness", "5"]));
        let mut bad = p.clone();
        bad["witness"] = json!(3);
        assert!(!replay(f, &bad, &["--local", "--witness", "3"]));
    });
}

#[test]
fn no_circular_or_unbound_calls() {
    let mut conditional = call(1, 0, &[1]);
    if let Opcode::Call { predicate, .. } = &mut conditional {
        predicate.push_addition_term(F::one(), W(9));
    }
    let mut wrong_arity = call(1, 0, &[1]);
    if let Opcode::Call { inputs, .. } = &mut wrong_arity {
        inputs.clear();
    }
    for op in [
        conditional,
        wrong_arity,
        call(1, 9, &[1]),
        call(1, 0, &[1, 2]),
    ] {
        with_input(
            artifact(vec![
                circuit(vec![op], &[1]),
                circuit(vec![add(0, 1)], &[1]),
            ]),
            |f| {
                let r = prove(f, &["--format", "json"]);
                let v: Value = serde_json::from_slice(&r.stdout).unwrap();
                assert_eq!(v["outputs"][0]["status"], "unknown", "{v}");
            },
        );
    }
    with_input(
        artifact(vec![circuit(vec![call(1, 0, &[1])], &[1]); 2]),
        |f| {
            let r = prove(f, &["--format", "json"]);
            let v: Value = serde_json::from_slice(&r.stdout).unwrap();
            assert_eq!(v["verified"], 0);
        },
    );
}
#[test]
fn compact_graph_replays_selected_prefix() {
    let a = artifact(vec![
        circuit(vec![call(1, 0, &[1]), add(1, 2), add(2, 3)], &[1, 2, 3]),
        circuit(vec![add(0, 1)], &[1]),
    ]);
    with_input(a, |f| {
        let r = prove(f, &["--shared"]);
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let mut v: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert_eq!(v["nodes"].as_array().unwrap().len(), 2);
        assert_eq!(v["nodes"][1][2], json!([[0], [1], [2]]));
        assert!(v["outputs"][0].get("proof").is_none());
        for w in ["1", "2", "3"] {
            assert!(replay(f, &v, &["--local", "--from-prove", "--witness", w]));
        }
        let args = ["--local", "--from-prove", "--witness", "2"];
        let mut bad = v.clone();
        bad["outputs"][1]["local_ref"]["end"] = json!(1);
        assert!(!replay(f, &bad, &args));
        bad = v.clone();
        bad["nodes"][0][2] = json!([]);
        assert!(!replay(f, &bad, &args));
        v["status"] = json!("ignored");
        assert!(replay(f, &v, &args));
        v["nodes"][1][2][0] = json!([1]);
        assert!(!replay(f, &v, &args));
    });
}
#[test]
fn mixed_three_by_three_now_has_a_portable_proof() {
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    let one = F::one();
    let mut ops = vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
        input: FunctionInput::Witness(W(0)),
        num_bits: 8,
    })];
    for (a, b) in [(one, one), (-one, one), (one, -one)] {
        let mut e = Expression::default();
        for (w, k) in [(0, -one), (1, one), (2, a), (3, b)] {
            e.push_addition_term(k, W(w));
        }
        ops.push(Opcode::AssertZero(e));
    }
    with_input(artifact(vec![circuit(ops, &[1])]), |f| {
        let r = prove(f, &["--shared", "-vvvv"]);
        let v: Value = serde_json::from_slice(&r.stdout).unwrap();
        let t = &v["outputs"][0];
        assert_eq!(t["method"], "local");
        assert_eq!(t["status"], "verified");
        assert_eq!(t["local_ref"]["schema"], "dovod-local-bn254-v4");
        let log = String::from_utf8_lossy(&r.stderr);
        assert!(log.contains("[combination]") && log.contains("Δw1 = 0"));
        assert!(replay(
            f,
            &v,
            &["--local", "--from-prove", "--witness", "1"]
        ));
    });
}

#[test]
fn nonzero_evidence_and_program_ids_are_not_interchangeable() {
    let make = |constant| {
        let mut inv = Expression {
            q_c: constant,
            ..Default::default()
        };
        inv.push_multiplication_term(F::one(), W(0), W(2));
        let mut eq = Expression::default();
        eq.push_multiplication_term(F::one(), W(0), W(1));
        artifact(vec![circuit(
            vec![Opcode::AssertZero(eq), Opcode::AssertZero(inv)],
            &[1],
        )])
    };
    with_input(json!({"functions":[make(F::one()),make(F::zero())]}), |f| {
        let r = prove(f, &["--shared"]);
        let mut v: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert_eq!(v["verified"], 1);
        let args = [
            "--local",
            "--from-prove",
            "--witness",
            "1",
            "--program",
            "0",
        ];
        assert!(replay(f, &v, &args));
        v["nodes"][0][0] = json!(1);
        assert!(!replay(f, &v, &args));
        v["outputs"][1]["local_ref"] = v["outputs"][0]["local_ref"].clone();
        assert!(!replay(
            f,
            &v,
            &[
                "--local",
                "--from-prove",
                "--witness",
                "1",
                "--program",
                "1"
            ]
        ));
    });
}
// Replace E0 by E0 - E1, then add w1*w5 to E0 and subtract it
// from E2. The output identity survives. Every w1 is now admissible
// (choose w5=1-w1), so no monic pivot can eliminate that coordinate.
pub(super) fn coupled_quadratic() -> Program<F> {
    let a: Value = serde_json::from_str(include_str!(
        "../../experiments/positive_quadratic/results/inputs/A_1.json"
    ))
    .unwrap();
    let mut p = Program::<F>::deserialize_program(
        &STANDARD.decode(a["bytecode"].as_str().unwrap()).unwrap(),
    )
    .unwrap();
    let Opcode::AssertZero(e) = &mut p.functions[0].opcodes[0] else {
        unreachable!()
    };
    e.linear_combinations = vec![(-F::one(), W(2)), (F::one(), W(0))];
    e.push_multiplication_term(F::one(), W(1), W(5));
    let Opcode::AssertZero(e) = &mut p.functions[0].opcodes[2] else {
        unreachable!()
    };
    e.push_multiplication_term(-F::one(), W(1), W(5));
    p
}

pub(super) fn with_coupled_quadratic(check: impl FnOnce(&str)) {
    with_input(artifact(coupled_quadratic().functions), check);
}

#[test]
fn nonlocal_callee_transfers_a_verdict_not_a_local_certificate() {
    let mut p = coupled_quadratic();
    p.functions.insert(0, circuit(vec![call(1, 0, &[1])], &[1]));
    with_input(artifact(p.functions), |f| {
        let r = prove(f, &["--format", "json", "-vvv"]);
        let v: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert_eq!(v["outputs"][1]["method"], "quadratic");
        assert_eq!(
            v["outputs"][0]["status"],
            "verified",
            "{}",
            String::from_utf8_lossy(&r.stderr)
        );
        assert!(v["outputs"][0].get("proof").is_none());
    });
}

#[test]
fn shared_packs_real_dependencies_and_replays() {
    // Two callers have overlapping but incomparable sets. Each may keep one ID private.
    let caller = |first: usize| {
        let mut ops: Vec<_> = (0..14)
            .map(|i| call(first + i, i as u32, &[i as u32 + 1]))
            .collect();
        ops.extend((14..54).map(|i| add(i, i + 1)));
        circuit(ops, &(14..=54).collect::<Vec<_>>())
    };
    let mut funcs = vec![caller(2), caller(3)];
    funcs.extend((0..15).map(|_| circuit(vec![add(0, 1)], &[1])));
    with_input(artifact(funcs), |f| {
        let old = prove(f, &["--shared"]);
        let new = prove(f, &["--shared", "--pack-deps", "1"]);
        assert!(
            new.status.success(),
            "{}",
            String::from_utf8_lossy(&new.stderr)
        );
        let base: Value = serde_json::from_slice(&old.stdout).unwrap();
        let mut v: Value = serde_json::from_slice(&new.stdout).unwrap();
        assert_eq!(v["schema"], "dovod-prove-shared-v2");
        assert!(new.stdout.len() < old.stdout.len());
        assert_eq!(base["nodes"], v["nodes"]);
        assert_eq!(
            v["dictionaries"],
            json!([[0, (3..=15).collect::<Vec<_>>()]])
        );
        for circuit in ["0", "1"] {
            for w in ["14", "33", "54"] {
                assert!(replay(
                    f,
                    &v,
                    &[
                        "--local",
                        "--from-prove",
                        "--circuit",
                        circuit,
                        "--witness",
                        w
                    ]
                ));
            }
        }
        let args = ["--local", "--from-prove", "--witness", "14"];
        for bad in [
            json!(["0", [2]]),
            json!(["ffffffffffffffff", [2]]),
            json!(["1fff", [3]]),
            json!(["1fff", [2, 2]]),
        ] {
            let mut copy = v.clone();
            copy["outputs"][0]["local_ref"]["dependencies"] = bad;
            assert!(!replay(f, &copy, &args));
        }
        v["dictionaries"][0][1][0] = json!(2);
        assert!(!replay(f, &v, &args));
    });
}

#[test]
fn reuse_only_within_the_same_call_frontier() {
    let input = artifact(vec![
        circuit(
            vec![call(1, 0, &[1]), add(1, 2), call(2, 2, &[3]), add(3, 4)],
            &[0, 1, 2, 3, 4],
        ),
        circuit(vec![add(0, 1)], &[1]),
        circuit(vec![add(0, 1)], &[1]),
    ]);
    with_input(input, |f| {
        let out = prove(f, &["--shared", "-vvv"]);
        assert!(out.status.success());
        let report: Value = serde_json::from_slice(&out.stdout).unwrap();
        let args = ["--local", "--from-prove", "--witness"];
        for (w, ids) in [
            json!([]),
            json!([1]),
            json!([1]),
            json!([1, 2]),
            json!([1, 2]),
        ]
        .iter()
        .enumerate()
        {
            assert_eq!(report["outputs"][w]["local_ref"]["dependencies"], *ids);
            assert!(replay(
                f,
                &report,
                &[args[0], args[1], args[2], &w.to_string()]
            ));
        }
        let log = String::from_utf8(out.stderr).unwrap();
        assert_eq!(log.matches("[deps] reuse").count(), 2, "{log}");
        assert_eq!(
            prove(f, &["--shared", "--pack-deps", "1"]).stdout,
            out.stdout
        );
    });
}

#[test]
fn packed_topology_and_program_isolation() {
    // Definitions are numbered caller before callee; dependency order is reversed.
    let nested = |depth: u32| {
        let mut ops = vec![call(1, 0, &[1])];
        ops.extend((1..=60).map(|i| add(i, i + 1)));
        let mut funcs = vec![circuit(ops, &(1..=61).collect::<Vec<_>>())];
        for i in 1..depth {
            funcs.push(circuit(vec![call((i + 1) as usize, 0, &[1])], &[1]));
        }
        funcs.push(circuit(vec![add(0, 1)], &[1]));
        artifact(funcs)
    };
    with_input(json!({"functions":[nested(16),nested(20)]}), |f| {
        let out = prove(f, &["--shared", "--pack-deps", "0"]);
        assert!(out.status.success());
        let v: Value = serde_json::from_slice(&out.stdout).unwrap();
        assert_eq!(v["dictionaries"].as_array().unwrap().len(), 2);
        for p in ["0", "1"] {
            assert!(replay(
                f,
                &v,
                &["--local", "--from-prove", "--program", p, "--witness", "61"]
            ));
        }
        let args = ["--local", "--from-prove", "--witness", "1"];
        for corrupt in [
            json!([]),
            json!([v["dictionaries"][1]]),
            json!([v["dictionaries"][0], v["dictionaries"][0]]),
        ] {
            let mut bad = v.clone();
            bad["dictionaries"] = corrupt;
            assert!(!replay(f, &bad, &args));
        }
        let mut bad = v.clone();
        bad["nodes"].as_array_mut().unwrap().swap(0, 1);
        assert!(!replay(f, &bad, &args));
        let mut bad = v.clone();
        bad["schema"] = json!("dovod-prove-shared-v1");
        assert!(!replay(f, &bad, &args));
    });
    with_input(nested(65), |f| {
        let old = prove(f, &["--shared"]);
        let packed = prove(f, &["--shared", "--pack-deps", "0"]);
        assert!(old.status.success() && packed.status.success());
        assert_eq!(old.stdout, packed.stdout);
    });
}

#[test]
fn packing_is_opt_in_and_bounded() {
    for flags in [
        vec!["--pack-deps", "0"],
        vec!["--shared", "--pack-deps", "65"],
    ] {
        let bad = prove(super::CUBIC, &flags);
        assert!(!bad.status.success() && bad.stdout.is_empty());
    }
    let shared = prove(super::CUBIC, &["--shared"]);
    assert!(shared.status.success());
    assert_eq!(
        shared.stdout,
        prove(super::CUBIC, &["--shared", "--pack-deps", "0"]).stdout
    );
}

fn cancellation(sign: F) -> Circuit<F> {
    let mut shift = Expression::default();
    shift.push_addition_term(F::one(), W(2));
    shift.push_addition_term(-F::one(), W(0));
    shift.push_multiplication_term(-F::one(), W(3), W(4));
    let mut out = Expression::default();
    out.push_addition_term(F::one(), W(1));
    out.push_addition_term(-F::one(), W(2));
    out.push_multiplication_term(sign, W(4), W(3));
    circuit(
        vec![Opcode::AssertZero(shift), Opcode::AssertZero(out)],
        &[1],
    )
}

#[test]
fn cancel_free_product_and_reject_wrong_sign() {
    use sha2::{Digest, Sha256};
    let mut c = cancellation(F::one());
    c.opcodes.push(add(1, 5));
    c.return_values = PublicInputs([W(0), W(1), W(5)].into());
    let mut proof = Value::Null;
    with_input(artifact(vec![c]), |file| {
        let r = prove(file, &["--format", "json"]);
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let v: Value = serde_json::from_slice(&r.stdout).unwrap();
        let outputs = &v["outputs"];
        assert_eq!(outputs[0]["proof"]["schema"], "dovod-local-bn254-v1");
        assert!(replay(
            file,
            &outputs[0]["proof"],
            &["--witness", "0", "--local"]
        ));
        proof = outputs[1]["proof"].clone();
        assert_eq!(proof["steps"], json!([{"combination":[[0,"1"],[1,"1"]]}]));
        let args = ["--witness", "1", "--local"];
        assert!(replay(file, &proof, &args));
        assert!(replay(
            file,
            &outputs[2]["proof"],
            &["--witness", "5", "--local"]
        ));
        assert!(!replay(file, &proof, &["--witness", "5", "--local"]));
        for bad in [
            json!([[0, "1"], [1, "2"]]),
            json!([[0, "2"], [1, "2"]]),
            json!([[0, "01"], [1, "1"]]),
            json!([[0, "1"], [0, "1"]]),
            json!([[0, "1"], [99, "1"]]),
            json!([]),
        ] {
            let mut p = proof.clone();
            p["steps"][0]["combination"] = bad;
            assert!(!replay(file, &p, &args));
        }
        let mut p = proof.clone();
        p["schema"] = json!("dovod-local-bn254-v1");
        assert!(!replay(file, &p, &args));
        p = proof.clone();
        p["fixed"] = json!("public");
        assert!(!replay(
            file,
            &p,
            &["--witness", "1", "--local", "--fixed", "public"]
        ));
    });
    // With the opposite sign y=x+2*t*v. Even a matching artifact hash
    // must not allow the old combination to certify this new claim.
    with_input(artifact(vec![cancellation(-F::one())]), |file| {
        let args = ["--witness", "1", "--local"];
        assert!(!replay(file, &proof, &args));
        proof["artifact_sha256"] = json!(format!(
            "{:064x}",
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()))
        ));
        assert!(!replay(file, &proof, &args));
    });
}

#[test]
fn combinations_in_callees_are_checked_in_shared_reports() {
    with_input(
        artifact(vec![
            circuit(vec![call(1, 0, &[1])], &[1]),
            cancellation(F::one()),
        ]),
        |file| {
            let r = prove(file, &["--shared"]);
            let mut v: Value = serde_json::from_slice(&r.stdout).unwrap();
            let args = ["--witness", "1", "--local", "--from-prove"];
            assert_eq!(
                v["outputs"][0]["local_ref"]["schema"],
                "dovod-local-bn254-v4"
            );
            assert!(replay(file, &v, &args));
            v["nodes"][0][2][0]["combination"][0][1] = json!("2");
            assert!(!replay(file, &v, &args));
        },
    );
}

#[test]
fn dense_blocks_and_rank_deficient_controls() {
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    use std::process::Command;
    // The full matrix I+J has determinant n+1. Repeating the first
    // equation in place of the last leaves the direction (1,...,1,-n).
    for n in [3, 5, 8, 16, 32, 63] {
        for singular in [false, true] {
            let mut ops = vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                input: FunctionInput::Witness(W(0)),
                num_bits: 8,
            })];
            for i in 1..=n {
                let mut e = Expression::default();
                let diag = if singular && i == n { 1 } else { i };
                for j in 1..=n {
                    e.push_addition_term(
                        if diag == j {
                            F::one() + F::one()
                        } else {
                            F::one()
                        },
                        W(j),
                    );
                }
                e.push_addition_term(-F::one(), W(0));
                ops.push(Opcode::AssertZero(e));
            }
            with_input(artifact(vec![circuit(ops, &[1])]), |file| {
                let args = ["--local", "--witness", "1"];
                let r = Command::new(super::BIN)
                    .args(["proof", "create", file])
                    .args(args)
                    .output()
                    .unwrap();
                if singular {
                    assert!(!r.status.success());
                    assert!(String::from_utf8_lossy(&r.stderr).contains("no local certificate"));
                } else {
                    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
                    let p: Value = serde_json::from_slice(&r.stdout).unwrap();
                    assert_eq!(
                        p["steps"][0]["combination"].as_array().unwrap().len(),
                        n as usize
                    );
                    assert!(replay(file, &p, &args));
                }
            });
        }
    }
}

#[test]
fn bitwise_steps_require_determined_inputs_or_a_zero_identity() {
    use acir::circuit::opcodes::{BlackBoxFuncCall as B, FunctionInput as I};
    use sha2::{Digest, Sha256};
    let x = I::Witness(W(0));
    let t = I::Witness(W(2));
    let zero = I::Constant(F::zero());
    let one = I::Constant(F::one());
    let output = W(1);
    for (lhs, rhs, xor, num_bits, valid) in [
        (x, one, true, 8, true),
        (t, t, true, 8, true),
        (zero, t, false, 8, true),
        (t, zero, false, 8, true),
        (x, one, false, 32, true),
        (t, x, true, 8, false),
        (one, t, false, 8, false),
        (t, t, false, 8, false),
        (t, t, true, F::max_num_bits(), false),
    ] {
        let op = if xor {
            B::XOR {
                lhs,
                rhs,
                output,
                num_bits,
            }
        } else {
            B::AND {
                lhs,
                rhs,
                output,
                num_bits,
            }
        };
        let a = artifact(vec![circuit(vec![Opcode::BlackBoxFuncCall(op)], &[1])]);
        with_input(a, |file| {
            let args = ["--witness", "1", "--local"];
            let r = std::process::Command::new(super::BIN)
                .args(["proof", "create", file])
                .args(args)
                .output()
                .unwrap();
            assert_eq!(
                r.status.success(),
                valid,
                "{lhs:?} {rhs:?} xor={xor} width={num_bits}"
            );
            // Also check a hand-authored single-opcode claim on every control.
            let hash =
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
            let p = json!({"schema":"dovod-local-bn254-v4","artifact_sha256":format!("{hash:064x}"),
                "program":0,"circuit":0,"fixed":"all-params","witness":1,"steps":[[0]]});
            assert_eq!(replay(file, &p, &args), valid);
            if valid {
                let v: Value = serde_json::from_slice(&r.stdout).unwrap();
                assert!(replay(file, &v, &args));
                let r = prove(file, &["--shared", "-vvvv"]);
                assert!(r.status.success());
                assert!(String::from_utf8_lossy(&r.stderr).contains("[bitwise]"));
            }
        });
    }
}

fn range(w: u32, num_bits: u32) -> Opcode<F> {
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
        input: FunctionInput::Witness(W(w)),
        num_bits,
    })
}

fn division_row(d: u32) -> Opcode<F> {
    let mut row = Expression::default();
    for (w, k) in [(0, -F::one()), (1, F::from(d)), (2, F::one())] {
        row.push_addition_term(k, W(w));
    }
    Opcode::AssertZero(row)
}

fn check_division(ops: Vec<Opcode<F>>, valid: bool) {
    use sha2::{Digest, Sha256};
    with_input(artifact(vec![circuit(ops, &[2])]), |file| {
        // The dividend is private. Without fixing it, neither a correct
        // last-row guard nor a tight operand width makes the output unique.
        for (fixed, expected) in [("all-params", valid), ("public", false)] {
            let out = std::process::Command::new(super::BIN)
                .args(["scan", file, "--no-solve", "--fixed", fixed])
                .args(["--targets", "returns", "--format", "json"])
                .output()
                .unwrap();
            assert!(
                out.status.success(),
                "{}",
                String::from_utf8_lossy(&out.stderr)
            );
            let report: Value = serde_json::from_slice(&out.stdout).unwrap();
            assert_eq!(report["summary"]["targets"], 1);
            assert_eq!(
                report["programs"][0]["circuits"][0]["targets"][0]["status"],
                if expected { "verified" } else { "unknown" },
                "{fixed}"
            );
        }
        let args = ["--local", "--witness", "2"];
        let r = std::process::Command::new(super::BIN)
            .args(["proof", "create", file])
            .args(args)
            .output()
            .unwrap();
        assert_eq!(
            r.status.success(),
            valid,
            "{}",
            String::from_utf8_lossy(&r.stderr)
        );
        let hash =
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
        let claim = json!({"schema":"dovod-local-bn254-v4","artifact_sha256":format!("{hash:064x}"),
            "program":0,"circuit":0,"fixed":"all-params","witness":2,"steps":[{"division":0}]});
        assert_eq!(replay(file, &claim, &args), valid);
        if valid {
            let p: Value = serde_json::from_slice(&r.stdout).unwrap();
            assert!(replay(file, &p, &args));
        }
    });
}

#[test]
fn remainder_requires_a_strict_bound_and_no_shift_wrap() {
    // At x=7, both (0,7) and (1,0) fit the raw bit widths.
    for (offset, valid) in [(F::one(), true), (F::zero(), false), (-F::one(), false)] {
        let mut shift = Expression {
            q_c: offset,
            ..Default::default()
        };
        shift.push_addition_term(F::one(), W(2));
        shift.push_addition_term(-F::one(), W(3));
        check_division(
            vec![
                division_row(7),
                range(1, 6),
                range(2, 3),
                range(3, 3),
                Opcode::AssertZero(shift),
            ],
            valid,
        );
    }
}

#[test]
fn field_cast_requires_the_last_quotient_guard() {
    let one = F::one();
    // p = 256*cap + 1. Without the guard, (cap,1) and (0,0)
    // represent the same field element with different low bytes.
    let cap = -one * F::from(256u32).inverse();
    let mut slack = Expression {
        q_c: -cap,
        ..Default::default()
    };
    slack.push_addition_term(one, W(1));
    slack.push_addition_term(one, W(3));
    for (edge, zero, valid) in [
        (cap, true, true),
        (cap, false, false),
        (cap - one, true, false),
    ] {
        let mut gate = Expression {
            q_c: one,
            ..Default::default()
        };
        gate.push_addition_term(-one, W(4));
        gate.push_addition_term(-edge, W(5));
        gate.push_multiplication_term(one, W(1), W(5));
        let mut ops = vec![
            division_row(256),
            range(1, 246),
            range(2, 8),
            range(3, 246),
            Opcode::AssertZero(slack.clone()),
            Opcode::AssertZero(gate),
        ];
        if zero {
            let mut product = Expression::default();
            product.push_multiplication_term(one, W(4), W(2));
            ops.push(Opcode::AssertZero(product));
        }
        check_division(ops, valid);
    }
}

#[test]
fn cast_with_nonzero_last_remainder_checks_the_exact_limit() {
    // p = 2^32 * cap + 0xf0000001. At q=cap, one more admissible
    // remainder would give a second representation of field zero.
    let one = F::one();
    let d = F::from(1u64 << 32);
    let cap = -F::from(0xf0000001u32) * d.inverse();
    let offset = F::from(0x0fffffffu32);
    for (shift, valid) in [(offset, true), (offset - one, false), (-one, false)] {
        let mut row = Expression::default();
        row.push_addition_term(-one, W(0));
        row.push_addition_term(d, W(1));
        row.push_addition_term(one, W(2));
        let mut slack = Expression {
            q_c: -cap,
            ..Default::default()
        };
        slack.push_addition_term(one, W(1));
        slack.push_addition_term(one, W(3));
        let mut gate = Expression {
            q_c: one,
            ..Default::default()
        };
        gate.push_addition_term(-one, W(4));
        gate.push_addition_term(-cap, W(5));
        gate.push_multiplication_term(one, W(1), W(5));
        let mut last = Expression::default();
        last.push_addition_term(-one, W(6));
        last.push_addition_term(shift, W(4));
        last.push_multiplication_term(one, W(2), W(4));
        check_division(
            vec![
                Opcode::AssertZero(row),
                range(1, 222),
                range(2, 32),
                range(3, 222),
                Opcode::AssertZero(slack),
                Opcode::AssertZero(gate),
                Opcode::AssertZero(last),
                range(6, 32),
            ],
            valid,
        );
    }
}

#[test]
fn bitwise_operands_bound_the_remainder_even_without_range() {
    use acir::circuit::opcodes::{BlackBoxFuncCall as B, FunctionInput as I};
    // q and r occur only as operands. At width 4, (q,r) = (0,8) and
    // (1,0) are both consistent with input 8. At width 3 only (1,0) is.
    for (num_bits, valid) in [
        (3, true),
        (4, false),
        (0, false),
        (F::max_num_bits(), false),
    ] {
        for op in [
            B::XOR {
                lhs: I::Witness(W(1)),
                rhs: I::Witness(W(2)),
                output: W(3),
                num_bits,
            },
            B::AND {
                lhs: I::Witness(W(2)),
                rhs: I::Witness(W(1)),
                output: W(3),
                num_bits,
            },
        ] {
            check_division(vec![division_row(8), Opcode::BlackBoxFuncCall(op)], valid);
        }
    }
}

#[path = "memory.rs"]
mod memory;

#[path = "joint.rs"]
mod joint;

#[path = "scan.rs"]
mod scan;

#[path = "tree.rs"]
mod tree;

#[path = "sparse.rs"]
mod sparse;

#[path = "strong.rs"]
mod strong;
