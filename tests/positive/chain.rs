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
