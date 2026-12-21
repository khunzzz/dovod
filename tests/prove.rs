#[path = "prove/composition.rs"]
mod composition;
use serde_json::Value;
use std::{
    io::Write,
    process::{Command, Output, Stdio},
};

const BIN: &str = env!("CARGO_BIN_EXE_dovod");
const CUBIC: &str = "examples/certificates/cubic.json";

#[test]
fn math_trace_shows_the_checked_identity_only_at_level_four() {
    composition::with_coupled_quadratic(|file| {
        let old = prove(file, &["-vvv", "--format", "json"]);
        let new = prove(file, &["-vvvv", "--format", "json"]);
        assert!(new.status.success());
        assert_eq!(old.stdout, new.stdout);
        assert!(
            !String::from_utf8(old.stderr)
                .unwrap()
                .contains("[equation]")
        );
        let log = String::from_utf8(new.stderr).unwrap();
        for line in [
            "[goal] p0/c0/w3 BN254 fixed=[w0]",
            "[equation] E0: w1^2 + w1*w5 - w2 + w0 = 0",
            "[equation] E1: w2 - w0 - w1 = 0",
            "[equation] E2: -w2^2 + 2*w0*w1 - w1*w5 + w3 + w1 = 0",
            "[identity] w3 - (w0^2) = E0 + (w0 + w1 + w2 + 1)*E1 + E2",
            "[substitute] E0 = E1 = E2 = 0 => w3 = w0^2",
        ] {
            assert!(log.contains(line), "missing {line}: {log}");
        }
    });
}

#[test]
fn math_trace_follows_local_dependencies_without_changing_stdout() {
    let a = prove(CUBIC, &["-vvv"]);
    let b = prove(CUBIC, &["-vvvv"]);
    assert!(b.status.success());
    assert_eq!(a.stdout, b.stdout);
    let log = String::from_utf8(b.stderr).unwrap();
    assert!(log.contains("[substitute] E0 => w3 = w0^2 + w1"), "{log}");
    assert!(
        log.contains("[substitute] E1 => w2 = ") && log.contains("+ 7"),
        "{log}"
    );
    assert!(log.contains("[conclusion] w2(left) = w2(right)"));
    let mixed = prove("examples/artifacts/verified_unconstrained.json", &["-vvvv"]);
    let log = String::from_utf8(mixed.stderr).unwrap();
    assert!(log.contains("[equation] E1:") && log.contains("[equation] E2:"));
    assert!(!log.contains("[equation] E0:"));
}

#[test]
fn math_trace_pair_displays_checked_determinant() {
    use acir::{
        AcirField, FieldElement as F,
        circuit::{Circuit, Opcode, Program, PublicInputs},
        native_types::{Expression, Witness},
    };
    use base64::{Engine, engine::general_purpose::STANDARD};
    let mut c = Circuit {
        private_parameters: [Witness(7)].into(),
        return_values: PublicInputs([Witness(9)].into()),
        ..Default::default()
    };
    for k in [F::one(), -F::one()] {
        let mut e = Expression::default();
        e.push_addition_term(F::one(), Witness(4));
        e.push_addition_term(k, Witness(9));
        e.push_addition_term(-F::one(), Witness(7));
        c.opcodes.push(Opcode::AssertZero(e));
    }
    let p = Program {
        functions: vec![c],
        unconstrained_functions: vec![],
    };
    with_input(
        serde_json::json!({"bytecode":STANDARD.encode(Program::serialize_program(&p))}),
        |file| {
            let r = prove(file, &["-vvvv"]);
            assert!(r.status.success());
            let log = String::from_utf8(r.stderr).unwrap();
            assert!(log.contains("[rank] E0,E1 det=-2 != 0"), "{log}");
            assert!(log.contains("[substitute] w9 = "));
        },
    );
}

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
    let sent = child
        .stdin
        .take()
        .unwrap()
        .write_all(proof.to_string().as_bytes());
    let status = child.wait().unwrap();
    // A rejected claim (e.g. no returns) can exit before reading stdin.
    if let Err(e) = sent {
        assert_eq!(e.kind(), std::io::ErrorKind::BrokenPipe);
        assert_eq!(status.code(), Some(1));
    }
    status.success()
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
    composition::with_coupled_quadratic(|file| {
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
    });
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
    let mut p = composition::coupled_quadratic();
    // A_1 establishes w3 = x²; ask instead for x * w3.
    let mut eq = Expression::default();
    eq.push_addition_term(F::one(), Witness(4));
    eq.push_multiplication_term(-F::one(), Witness(0), Witness(3));
    p.functions[0].opcodes.push(Opcode::AssertZero(eq));
    p.functions[0].return_values = PublicInputs([Witness(4)].into());
    with_input(
        serde_json::json!({"bytecode": STANDARD.encode(Program::serialize_program(&p))}),
        |file| {
            let result = prove(file, &["-vvvv", "--format", "json"]);
            let log = String::from_utf8_lossy(&result.stderr);
            assert!(
                log.contains("[identity] w4 - (w0^3)") && log.contains("=> w4 = w0^3"),
                "{log}"
            );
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
fn nonzero_divisor_gets_a_replayable_proof() {
    let file = "examples/artifacts/verified_division_hint.json";
    let result = prove(file, &["--format", "json", "-vvvv"]);
    let v: Value = serde_json::from_slice(&result.stdout).unwrap();
    let t = &v["outputs"][0];
    assert_eq!(t["method"], "local");
    assert!(String::from_utf8_lossy(&result.stderr).contains("[divide]"));
    assert!(replay(file, &t["proof"], &["--local", "--witness", "2"]));
}

#[test]
fn isolated_smt_only_accepts_unsat_and_does_not_skip_other_returns() {
    use acir::{
        AcirField, FieldElement as F,
        circuit::{Circuit, Opcode, Program, PublicInputs},
        native_types::{Expression, Witness},
    };
    use base64::{Engine, engine::general_purpose::STANDARD};
    // w1*w3=0 and w1²+w3²=0 force both variables to zero over a
    // field. Neither equation by itself fixes one wire. w2 is free.
    let mut square = Expression::default();
    square.push_multiplication_term(F::one(), Witness(1), Witness(1));
    square.push_multiplication_term(F::one(), Witness(3), Witness(3));
    let mut product = Expression::default();
    product.push_multiplication_term(F::one(), Witness(1), Witness(3));
    let c = Circuit {
        return_values: PublicInputs([Witness(1), Witness(2)].into()),
        opcodes: vec![Opcode::AssertZero(square), Opcode::AssertZero(product)],
        ..Default::default()
    };
    let p = Program {
        functions: vec![c],
        unconstrained_functions: vec![],
    };
    with_input(
        serde_json::json!({"bytecode":STANDARD.encode(Program::serialize_program(&p))}),
        |file| {
            let result = prove(file, &["--format", "json", "-vvvv"]);
            let log = String::from_utf8_lossy(&result.stderr);
            assert!(log.contains("[query] w1: x2 != y2"), "{log}");
            assert!(log.contains("[conclusion] w1(left) = w1(right)"));
            assert!(!log.contains("[conclusion] w2") && !log.contains("[identity]"));
            assert_eq!(result.stdout, prove(file, &["--format", "json"]).stdout);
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
