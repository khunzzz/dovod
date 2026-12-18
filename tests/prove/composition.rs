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
fn propagation_can_verify_without_a_portable_proof() {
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
        assert_eq!(t["method"], "propagation");
        assert_eq!(t["status"], "verified");
        assert!(t.get("proof").is_none() && t.get("local_ref").is_none());
        let log = String::from_utf8_lossy(&r.stderr);
        assert!(
            log.contains("[conclusion]")
                && log.contains("no portable certificate")
                && !log.contains("[identity]")
        );
        assert!(!replay(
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
#[test]
fn nonlocal_callee_transfers_a_verdict_not_a_local_certificate() {
    let a: Value = serde_json::from_str(include_str!(
        "../../experiments/positive_quadratic/results/inputs/A_1.json"
    ))
    .unwrap();
    let mut p = Program::<F>::deserialize_program(
        &STANDARD.decode(a["bytecode"].as_str().unwrap()).unwrap(),
    )
    .unwrap();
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
