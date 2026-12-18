use super::*;
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode, Program, PublicInputs},
    native_types::{Expression, Witness},
};
use base64::{Engine, engine::general_purpose::STANDARD};
use std::{
    fs,
    path::PathBuf,
    sync::atomic::{AtomicUsize, Ordering},
};

struct Input(PathBuf);
impl Drop for Input {
    fn drop(&mut self) {
        let _ = fs::remove_file(&self.0);
    }
}
impl Input {
    fn new(json: Value) -> Self {
        static NEXT: AtomicUsize = AtomicUsize::new(0);
        let path = std::env::temp_dir().join(format!(
            "dovod-positive-{}-{}.json",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        let mut file = fs::File::create_new(&path).unwrap();
        file.write_all(&serde_json::to_vec(&json).unwrap()).unwrap();
        Self(path)
    }
    fn path(&self) -> &str {
        self.0.to_str().unwrap()
    }
}
// Neither the witness order nor the opcode order matches the proof dependency order.
fn cube() -> Value {
    let (x, z, y) = (Witness(7), Witness(4), Witness(3));
    let mul = |a, b, c| {
        let mut e = Expression::default();
        e.push_addition_term(F::one(), c);
        e.push_multiplication_term(-F::one(), a, b);
        Opcode::AssertZero(e)
    };
    let c = Circuit {
        private_parameters: [x].into(),
        return_values: PublicInputs([y].into()),
        opcodes: vec![
            mul(z, x, y),
            Opcode::AssertZero(Expression::default()),
            mul(x, x, z),
        ],
        ..Default::default()
    };
    let p = Program {
        functions: vec![c],
        unconstrained_functions: vec![],
    };
    json!({"bytecode":STANDARD.encode(Program::serialize_program(&p))})
}
#[test]
fn chosen_cost_precedes_total_degree_and_replay_checks_both() {
    let (x, b, y) = (Witness(1), Witness(2), Witness(3));
    let mut linear = Expression::default();
    linear.push_addition_term(F::one(), y);
    linear.push_addition_term(-F::one(), x);
    let mut square = Expression::default();
    square.push_addition_term(F::one(), y);
    square.push_multiplication_term(-F::one(), b, b);
    let circuit = Circuit {
        private_parameters: [x, b].into(),
        return_values: PublicInputs([y].into()),
        opcodes: vec![Opcode::AssertZero(linear), Opcode::AssertZero(square)],
        ..Default::default()
    };
    let program = Program {
        functions: vec![circuit],
        unconstrained_functions: vec![],
    };
    let file =
        Input::new(json!({"bytecode":STANDARD.encode(Program::serialize_program(&program))}));
    let opts = ["--profile", "10:10,1,1"];
    let call = ["proof", "optimize", file.path(), "--witness", "3"];
    for (index, opcode, costs) in [("0", 0, json!([[1, 10]])), ("1", 1, json!([[2, 2]]))] {
        let out = ok(invoke(
            &[&call[..], &opts, &["--cost-index", index]].concat(),
            &[],
        ));
        assert_eq!(out["steps"][0]["opcodes"], json!([opcode]));
        assert_eq!(
            ok(verify(file.path(), &out["proof"], &opts))["costs"],
            costs
        );
    }
    reject(
        invoke(&[&call[..], &["--cost-index", "1"]].concat(), &[]),
        "valid cost index",
    );
}

#[test]
fn minimum_degree_support_width_and_profile_cover() {
    let input = Input::new(cube());
    let opts = [
        "--degree",
        "4",
        "--profile",
        "3:1,1,1",
        "--profile",
        "6:2,2,2",
        "--profile",
        "40:1,1,1",
    ];
    let call = ["proof", "optimize", input.path(), "--witness", "3"];
    let result = ok(invoke(&[&call[..], &opts].concat(), &[]));
    assert_eq!(result["active_profiles"], json!([1]));
    assert_eq!(result["steps"][0]["opcodes"], json!([0, 2]));
    assert_eq!(result["steps"][0]["pathwidth"], 2);
    assert_eq!(result["steps"][0]["degree"], 3);
    assert_eq!(
        ok(verify(input.path(), &result["proof"], &opts))["costs"],
        json!([[3, 3, 6, 3]])
    );
    let via = ok(invoke(&[&call[..], &["--via", "4"]].concat(), &[]));
    assert_eq!(via["steps"][0]["opcodes"], json!([2]));
    assert_eq!(via["steps"][0]["pathwidth"], 1);
    assert_eq!(via["steps"][1]["opcodes"], json!([0]));
    reject(invoke(&call, &[]), "no certificate");
}

#[test]
fn cubic_and_composed_quadratic_proofs_agree() {
    let input = Input::new(cube());
    let f = input.path();
    reject(
        invoke(&["proof", "create", f, "--witness", "3"], &[]),
        "no certificate",
    );
    let direct = create(f, &["--degree", "3"]);
    assert_eq!(direct["statement"]["witnesses"], json!([7, 3, 4]));
    assert_eq!(direct["statement"]["opcodes"], json!([0, 2]));
    assert_eq!(direct["steps"][0]["h"], json!([["1", [3, 0, 0]]]));
    assert_eq!(
        ok(verify(f, &direct, &["--degree", "3"]))["costs"],
        json!([[3]])
    );
    let mut chain = create(f, &["--via", "4"]);
    assert_eq!(chain["statement"]["witnesses"], json!([7, 4, 3]));
    assert_eq!(
        ok(verify(f, &chain, &["--via", "4"]))["costs"],
        json!([[2], [2]])
    );
    reject(verify(f, &chain, &["--via", "4", "--bundle"]), "single");
    reject(verify(f, &chain, &[]), "statement mismatch");
    chain["steps"][0]["h"] = json!([["1", [0, 1, 0]]]);
    reject(verify(f, &chain, &["--via", "4"]), "depend only on inputs");
    for via in ["3", "7", "90"] {
        reject(
            invoke(&["proof", "create", f, "--witness", "3", "--via", via], &[]),
            "via",
        );
    }
    reject(
        invoke(
            &[
                "proof",
                "create",
                f,
                "--witness",
                "3",
                "--via",
                "4",
                "--via",
                "4",
            ],
            &[],
        ),
        "via",
    );
    reject(
        invoke(
            &[
                "proof",
                "create",
                f,
                "--witness",
                "3",
                "--degree",
                "3",
                "--fixed",
                "public",
            ],
            &[],
        ),
        "no certificate",
    );
}
#[test]
fn automatic_composition_is_rechecked_not_trusted() {
    let input = Input::new(cube());
    let f = input.path();
    let mut proof = create(f, &["--compose"]);
    assert_eq!(proof["statement"]["via"], json!([4]));
    assert_eq!(
        ok(verify(f, &proof, &["--compose"]))["costs"],
        json!([[2], [2]])
    );
    reject(verify(f, &proof, &[]), "statement mismatch");
    proof["steps"][0]["multipliers"][1] = json!([]);
    reject(verify(f, &proof, &["--compose"]), "identity failed");
    proof["statement"]["via"] = json!([3]);
    reject(verify(f, &proof, &["--compose"]), "via");
}

#[test]
fn compiled_cubic_example_does_not_need_a_handwritten_layout() {
    let f = "examples/certificates/cubic.json";
    let proof = ok(invoke(
        &["proof", "create", f, "--witness", "2", "--compose"],
        &[],
    ));
    assert_eq!(proof["statement"]["via"], json!([3]));
    assert_eq!(
        ok(invoke(
            &["proof", "verify", f, "-", "--witness", "2", "--compose"],
            proof.to_string().as_bytes()
        ))["status"],
        "verified"
    );
    let direct = ok(invoke(
        &["proof", "create", f, "--witness", "2", "--degree", "3"],
        &[],
    ));
    assert_eq!(
        direct["steps"][0]["h"],
        json!([
            ["7", [0, 0, 0, 0]],
            ["1", [1, 1, 0, 0]],
            ["1", [3, 0, 0, 0]]
        ])
    );
}

#[test]
fn bind_program_and_exact_file_bytes() {
    let b = cube();
    let artifact = Input::new(json!({"name":"demo","functions":[b,b]}));
    let proof = create(artifact.path(), &["--program", "1", "--degree", "3"]);
    ok(verify(
        artifact.path(),
        &proof,
        &["--program", "1", "--degree", "3"],
    ));
    reject(
        verify(
            artifact.path(),
            &proof,
            &["--program", "0", "--degree", "3"],
        ),
        "statement mismatch",
    );
    let edited = Input::new(json!({"name":"edited","functions":[b,b]}));
    reject(
        verify(edited.path(), &proof, &["--program", "1", "--degree", "3"]),
        "statement mismatch",
    );
}
#[test]
fn local_chain_reuses_only_identical_full_rank_blocks() {
    let make = |singular: bool| {
        let mut ops = Vec::new();
        for i in 1..=160 {
            for first in [true, false] {
                let mut e = Expression::default();
                e.push_addition_term(F::one(), Witness(2 * i));
                let sign = if first || (singular && i == 160) {
                    F::one()
                } else {
                    -F::one()
                };
                e.push_addition_term(sign, Witness(2 * i - 1));
                if first {
                    e.push_addition_term(-F::one(), Witness(2 * i - 2));
                }
                ops.push(Opcode::AssertZero(e));
            }
        }
        ops.reverse();
        let c = Circuit {
            private_parameters: [Witness(0)].into(),
            return_values: PublicInputs([Witness(320)].into()),
            opcodes: ops,
            ..Default::default()
        };
        let p = Program {
            functions: vec![c],
            unconstrained_functions: vec![],
        };
        Input::new(json!({"bytecode":STANDARD.encode(Program::serialize_program(&p))}))
    };
    let file = make(false);
    let create = |f: &str| invoke(&["proof", "create", f, "--local", "--witness", "320"], &[]);
    let verify = |f: &str, p: &Value| {
        invoke(
            &["proof", "verify", f, "-", "--local", "--witness", "320"],
            &serde_json::to_vec(p).unwrap(),
        )
    };
    let p = ok(create(file.path()));
    let receipt = ok(verify(file.path(), &p));
    assert_eq!(receipt["steps"], 160);
    assert_eq!(receipt["reused"], 159);
    let mut swapped = p.clone();
    swapped["steps"].as_array_mut().unwrap().reverse();
    reject(verify(file.path(), &swapped), "invalid local block");
    let mut short = p.clone();
    short["steps"].as_array_mut().unwrap().pop();
    reject(verify(file.path(), &short), "not established");
    let bad = make(true);
    reject(create(bad.path()), "no local certificate");
    reject(verify(bad.path(), &p), "statement mismatch");
    // Rebind the digest so the singular final matrix must be checked itself.
    use sha2::{Digest, Sha256};
    let mut forged = p;
    forged["artifact_sha256"] = json!(format!(
        "{:064x}",
        num_bigint::BigUint::from_bytes_be(&Sha256::digest(fs::read(bad.path()).unwrap()))
    ));
    reject(verify(bad.path(), &forged), "singular local block");
}

#[test]
fn local_single_steps_require_proved_factors_and_bind_inputs() {
    let file = Input::new(cube());
    let args = ["proof", "create", file.path(), "--local", "--witness", "3"];
    let p = ok(invoke(&args, &[]));
    assert_eq!(p["steps"], json!([[2], [0]]));
    let verify = |v: &Value, mode: &str| {
        invoke(
            &[
                "proof",
                "verify",
                file.path(),
                "-",
                "--local",
                "--witness",
                "3",
                "--fixed",
                mode,
            ],
            &serde_json::to_vec(v).unwrap(),
        )
    };
    assert_eq!(ok(verify(&p, "all-params"))["status"], "verified");
    reject(verify(&p, "public"), "statement mismatch");
    let mut wrong = p;
    wrong["steps"] = json!([[0]]);
    reject(verify(&wrong, "all-params"), "invalid local block");
    reject(
        invoke(&[args.as_slice(), &["--compose"]].concat(), &[]),
        "cannot be used",
    );
}
fn mixed_input(ops: Vec<Opcode<F>>, inputs: &[u32], ret: u32) -> Input {
    let c = Circuit {
        private_parameters: inputs.iter().copied().map(Witness).collect(),
        return_values: PublicInputs([Witness(ret)].into()),
        opcodes: ops,
        ..Default::default()
    };
    let p = Program {
        functions: vec![c],
        unconstrained_functions: vec![],
    };
    Input::new(json!({"bytecode": STANDARD.encode(Program::serialize_program(&p))}))
}
fn bound(w: u32, bits: u32) -> Opcode<F> {
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
        input: FunctionInput::Witness(Witness(w)),
        num_bits: bits,
    })
}
#[test]
fn retail_component_notes_and_summary() {
    let mut ops = vec![];
    for i in 1..=80 {
        ops.push(bound(i, 32));
        let mut e = Expression::default();
        e.push_addition_term(F::one(), Witness(i));
        e.push_addition_term(-F::one(), Witness(i - 1));
        ops.push(Opcode::AssertZero(e));
    }
    let f = mixed_input(ops, &[], 80);
    let args = [
        "scan",
        f.path(),
        "--format",
        "json",
        "--no-solve",
        "--no-refine",
    ];
    let full = ok(invoke(&args, &[]));
    let c = &full["programs"][0]["circuits"][0];
    assert_eq!(
        c["abstraction_groups"],
        json!([(0..80).collect::<Vec<_>>()])
    );
    assert_eq!(full["summary"]["unknown"], 81);
    for t in c["targets"].as_array().unwrap() {
        assert_eq!(t["abstraction_group"], 0);
    }
    let short = ok(invoke(&[&args[..], &["--summary-only"]].concat(), &[]));
    assert_eq!(short["summary"], full["summary"]);
    assert!(short["programs"][0]["circuits"][0].get("targets").is_none());
}

fn gated(divisor: u32, bit: bool, qbits: u32) -> Input {
    let mut split = Expression::default();
    for (k, w) in [(F::one(), 1), (-F::from(divisor), 2), (-F::one(), 3)] {
        split.push_multiplication_term(k, Witness(0), Witness(w));
    }
    let mut slack = Expression::default();
    for w in [0, 3] {
        slack.push_addition_term(F::one(), Witness(w));
    }
    slack.push_addition_term(-F::one(), Witness(4));
    slack.q_c = F::one();
    let mut y = Expression::default();
    y.push_multiplication_term(F::one(), Witness(2), Witness(0));
    y.push_addition_term(-F::one(), Witness(5));
    mixed_input(
        vec![
            Opcode::AssertZero(y),
            Opcode::AssertZero(split),
            bound(0, if bit { 1 } else { 3 }),
            bound(2, qbits),
            bound(3, 3),
            bound(4, 3),
            Opcode::AssertZero(slack),
        ],
        &[0, 1],
        5,
    )
}
#[test]
fn retail_guarded_products_not_raw_hints() {
    for (divisor, bit, width, expected) in [
        (6, true, 8, "verified"),
        (5, true, 8, "unknown"),
        (6, false, 8, "unknown"),
        (6, true, 254, "unknown"),
    ] {
        let f = gated(divisor, bit, width);
        let r = ok(invoke(
            &[
                "scan",
                f.path(),
                "--no-solve",
                "--no-refine",
                "--format",
                "json",
            ],
            &[],
        ));
        let ts = r["programs"][0]["circuits"][0]["targets"]
            .as_array()
            .unwrap();
        for i in 2..=5 {
            let t = ts.iter().find(|t| t["witness_index"] == i).unwrap();
            assert_eq!(t["status"], if i == 5 { expected } else { "unknown" });
        }
    }
}
#[test]
fn retail_mixed_local_rechecks_guards_and_ranges() {
    let f = gated(6, true, 8);
    let make = |path: &str| invoke(&["proof", "create", path, "--local", "--witness", "5"], &[]);
    let verify = |path: &str, p: &Value| {
        invoke(
            &["proof", "verify", path, "-", "--local", "--witness", "5"],
            &serde_json::to_vec(p).unwrap(),
        )
    };
    let mut p = ok(make(f.path()));
    assert_eq!(ok(verify(f.path(), &p))["status"], "verified");
    let mut tampered = p.clone();
    tampered["steps"][0] = json!([2]); // RANGE cannot assert a determined value.
    let reject_step = verify(f.path(), &tampered);
    assert!(!reject_step.status.success() && reject_step.stdout.is_empty());
    let mut short = p.clone();
    short["steps"].as_array_mut().unwrap().pop();
    reject(verify(f.path(), &short), "not established");
    let public = invoke(
        &[
            "proof",
            "create",
            f.path(),
            "--local",
            "--fixed",
            "public",
            "--witness",
            "5",
        ],
        &[],
    );
    reject(public, "no local certificate");
    let bad = gated(5, true, 8);
    assert!(!make(bad.path()).status.success());
    use sha2::{Digest, Sha256};
    p["artifact_sha256"] = json!(format!(
        "{:064x}",
        num_bigint::BigUint::from_bytes_be(&Sha256::digest(fs::read(bad.path()).unwrap()))
    ));
    assert!(!verify(bad.path(), &p).status.success());
}
