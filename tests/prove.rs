use serde_json::Value;
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};

const BIN: &str = env!("CARGO_BIN_EXE_dovod");
const CUBIC: &str = "examples/certificates/cubic.json";

#[test]
fn trace_is_incremental_and_does_not_change_the_report() {
    let quiet = prove(CUBIC, &["--format", "json"]);
    for (level, flag) in ["-v", "-vv", "-vvv"].iter().enumerate() {
        let run = prove(CUBIC, &[flag, "--format", "json"]);
        assert_eq!(run.stdout, quiet.stdout);
        let log = String::from_utf8(run.stderr).unwrap();
        assert!(log.contains("[circuit]"));
        assert_eq!(log.contains("[result]"), level >= 1);
        assert_eq!(log.contains("[replay]"), level >= 2);
        assert_eq!(log.contains("[skip]"), level >= 2);
        assert_eq!(log.contains("ms [load]"), level >= 2);
    }
}

#[test]
fn empty_and_malformed_inputs_do_not_verify() {
    use acir::{
        FieldElement as F,
        circuit::{Circuit, Program},
    };
    use base64::{Engine, engine::general_purpose::STANDARD};
    let p = Program::<F> {
        functions: vec![Circuit::default()],
        unconstrained_functions: vec![],
    };
    with_input(
        serde_json::json!({"bytecode":STANDARD.encode(Program::serialize_program(&p))}),
        |file| {
            let result = prove(file, &["--format", "json"]);
            let report: Value = serde_json::from_slice(&result.stdout).unwrap();
            assert_eq!(report["status"], "no_outputs");
            assert_eq!(result.status.code(), Some(2));
        },
    );
    with_input(serde_json::json!({"bytecode":"!"}), |file| {
        let result = prove(file, &[]);
        assert_eq!(result.status.code(), Some(1));
        assert!(result.stdout.is_empty());
    });
}

fn prove(file: &str, args: &[&str]) -> Output {
    Command::new(BIN)
        .args(["prove", file])
        .args(args)
        .output()
        .unwrap()
}

fn replay(file: &str, proof: &Value, args: &[&str]) -> bool {
    let mut child = Command::new(BIN)
        .args(["proof", "verify", file, "-"])
        .args(args)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .spawn()
        .unwrap();
    child
        .stdin
        .take()
        .unwrap()
        .write_all(proof.to_string().as_bytes())
        .unwrap();
    child.wait().unwrap().success()
}

#[test]
fn one_command_selects_returns_and_emits_replayable_evidence() {
    let plain = prove(CUBIC, &[]);
    assert!(
        plain.status.success(),
        "{}",
        String::from_utf8_lossy(&plain.stderr)
    );
    assert!(plain.stderr.is_empty());
    assert!(String::from_utf8_lossy(&plain.stdout).contains("1/1"));
    let traced = prove(CUBIC, &["-vvv", "--format", "json"]);
    assert!(
        traced.status.success(),
        "{}",
        String::from_utf8_lossy(&traced.stderr)
    );
    let report: Value = serde_json::from_slice(&traced.stdout).unwrap();
    assert_eq!(report["fixed"], "all-params");
    let target = &report["outputs"][0];
    assert_eq!(target["witness"], 2);
    assert_eq!(target["status"], "verified");
    assert!(replay(
        CUBIC,
        &target["proof"],
        &["--witness", "2", "--local"]
    ));
    assert!(!replay(
        CUBIC,
        &target["proof"],
        &["--witness", "3", "--local"]
    ));
    let log = String::from_utf8(traced.stderr).unwrap();
    for tag in ["[load]", "[local]", "[replay]", "w2", "steps=", "[summary]"] {
        assert!(log.contains(tag), "missing {tag}: {log}");
    }
}

#[test]
fn quadratic_fallback_is_a_checked_polynomial_certificate() {
    let file = "experiments/positive_quadratic/results/inputs/A_1.json";
    let result = prove(file, &["--format", "json", "-vvv"]);
    let report: Value = serde_json::from_slice(&result.stdout).unwrap();
    let target = &report["outputs"][0];
    assert_eq!(target["method"], "quadratic");
    assert_eq!(report["status"], "verified");
    assert!(replay(file, &target["proof"], &["--witness", "3"]));
    let mut tampered = target["proof"].clone();
    tampered["steps"] = serde_json::json!([]);
    assert!(!replay(file, &tampered, &["--witness", "3"]));
    let log = String::from_utf8(result.stderr).unwrap();
    assert!(log.contains("no local certificate") && log.contains("[quadratic]"));
}

fn with_input(json: Value, check: impl FnOnce(&str)) {
    use std::sync::atomic::{AtomicUsize, Ordering};
    static NEXT: AtomicUsize = AtomicUsize::new(0);
    let path = std::env::temp_dir().join(format!(
        "prove-{}-{}.json",
        std::process::id(),
        NEXT.fetch_add(1, Ordering::Relaxed)
    ));
    std::fs::File::create_new(&path)
        .unwrap()
        .write_all(json.to_string().as_bytes())
        .unwrap();
    check(path.to_str().unwrap());
    std::fs::remove_file(path).unwrap();
}

#[test]
fn escalates_degree_for_a_cubic_identity() {
    use acir::{
        AcirField, FieldElement as F,
        circuit::{Opcode, Program, PublicInputs},
        native_types::{Expression, Witness},
    };
    use base64::{Engine, engine::general_purpose::STANDARD};
    let a: Value = serde_json::from_str(include_str!(
        "../experiments/positive_quadratic/results/inputs/A_1.json"
    ))
    .unwrap();
    let mut p = Program::<F>::deserialize_program(
        &STANDARD.decode(a["bytecode"].as_str().unwrap()).unwrap(),
    )
    .unwrap();
    // A_1 establishes w3 = x²; ask instead for x * w3.
    let mut eq = Expression::default();
    eq.push_addition_term(F::one(), Witness(4));
    eq.push_multiplication_term(-F::one(), Witness(0), Witness(3));
    p.functions[0].opcodes.push(Opcode::AssertZero(eq));
    p.functions[0].return_values = PublicInputs([Witness(4)].into());
    with_input(
        serde_json::json!({"bytecode": STANDARD.encode(Program::serialize_program(&p))}),
        |file| {
            let result = prove(file, &["-vvv", "--format", "json"]);
            let report: Value = serde_json::from_slice(&result.stdout).unwrap();
            let target = &report["outputs"][0];
            assert_eq!(target["method"], "polynomial");
            assert!(replay(
                file,
                &target["proof"],
                &["--witness", "4", "--degree", "3"]
            ));
            assert!(!replay(
                file,
                &target["proof"],
                &["--witness", "4", "--degree", "2"]
            ));
        },
    );
}

#[test]
fn propagation_can_verify_without_a_portable_proof() {
    let result = prove(
        "examples/artifacts/verified_division_hint.json",
        &["--format", "json", "-vvv"],
    );
    let report: Value = serde_json::from_slice(&result.stdout).unwrap();
    let target = &report["outputs"][0];
    assert_eq!(target["method"], "propagation");
    assert_eq!(target["status"], "verified");
    assert!(target.get("proof").is_none());
    assert!(
        String::from_utf8(result.stderr)
            .unwrap()
            .contains("[propagation]")
    );
}

#[test]
fn isolated_smt_only_accepts_unsat_and_does_not_skip_other_returns() {
    use acir::{
        AcirField, FieldElement as F,
        circuit::{Circuit, Opcode, Program, PublicInputs},
        native_types::{Expression, Witness},
    };
    use base64::{Engine, engine::general_purpose::STANDARD};
    // w1² = 0 forces w1 = 0 over a field. w2 is not constrained.
    let mut square = Expression::default();
    square.push_multiplication_term(F::one(), Witness(1), Witness(1));
    let c = Circuit {
        return_values: PublicInputs([Witness(1), Witness(2)].into()),
        opcodes: vec![Opcode::AssertZero(square)],
        ..Default::default()
    };
    let p = Program {
        functions: vec![c],
        unconstrained_functions: vec![],
    };
    with_input(
        serde_json::json!({"bytecode":STANDARD.encode(Program::serialize_program(&p))}),
        |file| {
            let result = prove(file, &["--format", "json", "-vvv"]);
            let report: Value = serde_json::from_slice(&result.stdout).unwrap();
            assert_eq!(
                report["outputs"][0]["method"],
                "smt",
                "{}",
                String::from_utf8_lossy(&result.stderr)
            );
            assert_eq!(report["outputs"][1]["status"], "unknown");
            assert_eq!(report["verified"], 1);
            assert_eq!(report["total"], 2);
            assert_eq!(report["status"], "unknown");
            assert_eq!(result.status.code(), Some(2));
            assert!(String::from_utf8(result.stderr).unwrap().contains("UNSAT"));
        },
    );
}
