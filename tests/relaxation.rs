//! Exercise the real CLI on small ACIR programs, not the built-in catalogs.
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode, Program, PublicInputs, opcodes::AcirFunctionId},
    native_types::{Expression, Witness},
};
use base64::{Engine, engine::general_purpose::STANDARD};
use serde_json::{Value, json};
use std::{
    fs,
    process::Command,
    sync::atomic::{AtomicUsize, Ordering},
};

fn scan(functions: Vec<Circuit<F>>, options: &[&str]) -> Value {
    scan_with_lemmas(functions, options, "all")
}

// Preserve coverage of solver, refinement, child timeout and --no-solve:
// the default joint linear rule now proves this identity before SMT.
fn scan_without_linear(options: &[&str]) -> Value {
    scan_with_lemmas(
        cancellation(true),
        options,
        "single,euclid,condzero,blackbox",
    )
}

fn scan_with_lemmas(functions: Vec<Circuit<F>>, options: &[&str], lemmas: &str) -> Value {
    static ID: AtomicUsize = AtomicUsize::new(0);
    let file = std::env::temp_dir().join(format!(
        "dovod-relax-{}-{}.json",
        std::process::id(),
        ID.fetch_add(1, Ordering::Relaxed)
    ));
    let program = Program {
        functions,
        unconstrained_functions: vec![],
    };
    let artifact = json!({"bytecode":STANDARD.encode(Program::serialize_program(&program))});
    let handle = fs::File::create_new(&file).unwrap();
    serde_json::to_writer(handle, &artifact).unwrap();
    let out = Command::new(env!("CARGO_BIN_EXE_dovod"))
        .env("DOVOD_LEMMAS", lemmas)
        .arg("scan")
        .arg(&file)
        .args(["--targets", "returns", "--format", "json"])
        .args(options)
        .output()
        .unwrap();
    fs::remove_file(file).unwrap();
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

fn linear(plus: &[u32], minus: &[u32]) -> Opcode<F> {
    let mut row = Expression::default();
    for &i in plus {
        row.push_addition_term(F::one(), Witness(i));
    }
    for &i in minus {
        row.push_addition_term(-F::one(), Witness(i));
    }
    Opcode::AssertZero(row)
}

// The callee returns a bit t, not a function of x. In the caller
// a = x + t, b = t. Only y = a - b is forced, not y = a.
fn cancellation(cancel: bool) -> Vec<Circuit<F>> {
    let mut bit = Expression::default();
    bit.push_multiplication_term(F::one(), Witness(1), Witness(1));
    bit.push_addition_term(-F::one(), Witness(1));
    let callee = Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        return_values: PublicInputs([Witness(1)].into_iter().collect()),
        opcodes: vec![Opcode::AssertZero(bit)],
        ..Default::default()
    };
    let caller = Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        return_values: PublicInputs([Witness(4)].into_iter().collect()),
        opcodes: vec![
            Opcode::Call {
                id: AcirFunctionId::new(1),
                inputs: vec![Witness(0)],
                outputs: vec![Witness(1)],
                predicate: Expression {
                    q_c: F::one(),
                    ..Default::default()
                },
            },
            linear(&[0, 1], &[2]),
            linear(&[1], &[3]),
            if cancel {
                linear(&[4, 3], &[2])
            } else {
                linear(&[4], &[2])
            },
        ],
        ..Default::default()
    };
    vec![caller, callee]
}

fn output(report: &Value) -> &Value {
    &report["programs"][0]["circuits"][0]["targets"][0]
}

#[test]
fn joint_linear_cancellation_is_static_only_with_shared_x() {
    for (fixed, cancel, status) in [
        ("all-params", true, "verified"),
        ("public", true, "unknown"),
        ("all-params", false, "unknown"),
    ] {
        let r = scan(
            cancellation(cancel),
            &["--fixed", fixed, "--no-solve", "--no-refine"],
        );
        let t = output(&r);
        assert_eq!(t["status"], status, "{t}");
        assert_eq!(t["unsupported_opcodes"], json!([0]));
        assert_eq!(t["model"], "overapproximation");
        assert!(t["proof"].is_null());
        if status == "verified" {
            assert_eq!(t["decided_by"], "linear_propagation");
            assert_eq!(t["query_orig_constraint_count"], 0);
        }
    }
}

#[test]
fn cancellation_proved_without_assuming_call_is_a_function() {
    let report = scan_without_linear(&["--no-refine"]);
    let target = output(&report);
    assert_eq!(target["status"], "verified", "{target}");
    assert_eq!(target["decided_by"], "solver");
    assert_eq!(target["model"], "overapproximation");
    assert_eq!(target["unsupported_opcodes"], json!([0]));
    assert_eq!(target["proof"], "unsat_under_relaxation");
}

#[test]
fn relaxed_pair_without_full_validation_is_unknown() {
    for flags in [
        vec![],
        vec!["--no-refine"],
        vec!["--no-refine", "--target-timeout", "5000"],
        vec!["--no-certify"],
    ] {
        let report = scan(cancellation(false), &flags);
        let target = output(&report);
        assert_eq!(target["status"], "unknown", "{flags:?} {target}");
        assert_eq!(target["model"], "overapproximation");
        assert_eq!(target["unsupported_opcodes"], json!([0]));
        assert!(target["proof"].is_null());
        assert!(target["counterexample"].is_object());
        if flags.contains(&"--no-certify") {
            assert!(target["certificate"].is_null());
        } else {
            assert_eq!(target["certificate"]["status"], "incomplete");
        }
        let caller = &report["programs"][0]["circuits"][0];
        assert_eq!(caller["variables"]["outputs"]["nondeterministic"], 0);
        assert_eq!(caller["classification"], "indeterminate");
    }
}

#[test]
fn static_skip_and_public_mode_do_not_claim_a_proof() {
    for flags in [vec!["--no-solve"], vec!["--fixed", "public", "--no-refine"]] {
        let r = if flags.contains(&"--no-solve") {
            scan_without_linear(&flags)
        } else {
            scan(cancellation(true), &flags)
        };
        let t = output(&r);
        assert_eq!(t["status"], "unknown", "{t}");
        assert_eq!(t["unsupported_opcodes"], json!([0]));
        assert!(t["proof"].is_null());
    }
}

#[test]
fn relaxed_proof_survives_refinement_and_isolation() {
    for flags in [
        vec![],
        vec!["--no-refine", "--target-timeout", "5000"],
        vec!["--no-certify", "--no-refine"],
        vec![
            "--solver",
            "z3",
            "--theory",
            "nia",
            "--no-refine",
            "--target-timeout",
            "5000",
        ],
    ] {
        let report = scan_without_linear(&flags);
        let t = output(&report);
        assert_eq!(t["status"], "verified", "{flags:?} {t}");
        assert_eq!(t["proof"], "unsat_under_relaxation");
        assert_eq!(t["decided_by"], "solver");
        assert_eq!(t["unsupported_opcodes"], json!([0]));
    }
}

// At field width the bit decomposition is unavailable. The ACIR evaluator
// can still check x AND x = x directly, without relying on the SMT encoding.
fn wide_identity(offset: bool) -> Circuit<F> {
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    let mut relation = linear(&[0], &[1]);
    if offset && let Opcode::AssertZero(e) = &mut relation {
        e.q_c = F::one();
    }
    Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        return_values: PublicInputs([Witness(1)].into_iter().collect()),
        opcodes: vec![
            Opcode::BlackBoxFuncCall(BlackBoxFuncCall::AND {
                lhs: FunctionInput::Witness(Witness(0)),
                rhs: FunctionInput::Witness(Witness(0)),
                num_bits: F::max_num_bits(),
                output: Witness(1),
            }),
            relation,
        ],
        ..Default::default()
    }
}

#[test]
fn full_replay_accepts_valid_pair_only_and_honors_no_certify() {
    let flags = ["--no-refine", "--fixed", "public", "--exit-code-on-finding"];
    let report = scan(vec![wide_identity(false)], &flags[..3]);
    let t = output(&report);
    assert_eq!(t["status"], "unsafe", "{t}");
    assert_eq!(t["certificate"]["checked_opcodes"], 2);
    assert_eq!(t["certificate"]["status"], "certified");
    assert_eq!(
        report["programs"][0]["circuits"][0]["classification"],
        "output_nondeterminism"
    );
    let rejected = scan(vec![wide_identity(true)], &flags);
    assert_eq!(output(&rejected)["status"], "unknown");
    assert_eq!(output(&rejected)["certificate"]["status"], "refuted");
    let skipped = scan(
        vec![wide_identity(false)],
        &[
            "--fixed",
            "public",
            "--no-certify",
            "--exit-code-on-finding",
        ],
    );
    assert_eq!(output(&skipped)["status"], "unknown");
    assert_eq!(skipped["summary"]["unsafe"], 0);
}

#[test]
fn replay_cannot_skip_a_wireless_constraint() {
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    let mut circuit = wide_identity(false);
    circuit
        .opcodes
        .push(Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
            input: FunctionInput::Constant(F::from(7u32)),
            num_bits: 2,
        }));
    let report = scan(vec![circuit], &["--fixed", "public", "--no-refine"]);
    let t = output(&report);
    assert_eq!(t["status"], "unknown", "{t}");
    assert_eq!(t["certificate"]["status"], "refuted");
    assert_eq!(t["unsupported_opcodes"], json!([0, 2]));
}

#[test]
fn malformed_memory_is_not_assumed_to_be_a_pure_function() {
    use acir::circuit::opcodes::{BlockId, MemOp};
    let mut cs = cancellation(true);
    cs[0].opcodes[0] = Opcode::MemoryOp {
        block_id: BlockId::new(1),
        op: MemOp::read_at_mem_index(Witness(0), Witness(1)),
    };
    for flags in [vec!["--no-refine"], vec![]] {
        let r = scan(cs.clone(), &flags);
        let t = output(&r);
        assert_eq!(t["status"], "unsupported", "{t}");
        assert!(t["reason"].as_str().unwrap().contains("uninitialized"));
    }
}

#[test]
fn isolated_solver_keeps_an_already_proved_callee() {
    let mut cs = cancellation(false);
    cs[1].opcodes = vec![linear(&[0], &[1])];
    for flags in [
        vec!["--no-refine"],
        vec!["--no-refine", "--target-timeout", "5000"],
    ] {
        let r = scan(cs.clone(), &flags);
        let t = output(&r);
        assert_eq!(t["status"], "verified", "{flags:?} {t}");
        assert!(t["unsupported_opcodes"].is_null());
    }
}

#[test]
fn timeout_never_becomes_proof_or_finding() {
    let r = scan_without_linear(&[
        "--no-refine",
        "--target-timeout",
        "0",
        "--solver",
        "cvc5",
        "--theory",
        "nia",
    ]);
    let t = output(&r);
    assert_eq!(t["status"], "unknown");
    assert_eq!(t["unsupported_opcodes"], json!([0]));
    assert!(t["reason"].as_str().unwrap().contains("wall-clock"));
    assert!(t["proof"].is_null() && t["counterexample"].is_null());
}

#[test]
fn unrelated_output_and_static_proof_are_not_smt_proofs() {
    let mut cs = cancellation(false);
    cs[0].opcodes.push(linear(&[0], &[5]));
    cs[0].return_values = PublicInputs([Witness(4), Witness(5)].into_iter().collect());
    let r = scan(cs, &["--no-refine"]);
    let targets = &r["programs"][0]["circuits"][0]["targets"];
    assert_eq!(targets[0]["status"], "unknown");
    assert_eq!(targets[1]["status"], "verified");
    assert!(targets[1]["model"].is_null() && targets[1]["unsupported_opcodes"].is_null());
    let r = scan(vec![wide_identity(false)], &["--no-solve"]);
    let t = output(&r);
    assert_eq!(t["status"], "verified");
    assert_eq!(t["unsupported_opcodes"], json!([0]));
    assert!(t["proof"].is_null());
}

#[test]
fn cvc5_nia_free_return_has_no_certified_pair() {
    let mut cs = cancellation(false);
    cs[0].opcodes.truncate(1);
    cs[0].return_values = PublicInputs([Witness(1)].into_iter().collect());
    let r = scan(
        cs,
        &[
            "--solver",
            "cvc5",
            "--theory",
            "nia",
            "--no-refine",
            "--target-timeout",
            "5000",
        ],
    );
    let t = output(&r);
    assert_eq!(t["status"], "unknown", "{t}");
    assert_eq!(t["certificate"]["status"], "incomplete", "{t}");
}
