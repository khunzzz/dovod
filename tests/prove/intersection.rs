use super::*;

const FILE: &str = "examples/certificates/common_value.json";
const LOCAL: &[&str] = &["--local", "--witness", "1"];

fn common() -> Circuit<F> {
    let a: Value = serde_json::from_slice(&std::fs::read(FILE).unwrap()).unwrap();
    let mut c = Program::<F>::deserialize_program(
        &STANDARD.decode(a["bytecode"].as_str().unwrap()).unwrap(),
    )
    .unwrap()
    .functions
    .remove(0);
    // Keep only the six equations. The hint is not a premise.
    c.opcodes.remove(0);
    c
}

#[test]
fn monic_intersection_requires_the_second_equation_and_the_selected_scope() {
    let report = success(scan(
        FILE,
        &["--no-refine", "--local-proofs", "--strong-proofs"],
    ));
    assert_eq!(report["summary"]["targets"], 5);
    assert_eq!(report["summary"]["verified"], 5);
    assert!(replay(FILE, &report, &[LOCAL, &["--from-scan"]].concat()));
    let proof = checked(FILE, &[]);
    assert_eq!(proof["statement"]["schema"], "dovod-strong-bn254-v8");
    let checked_report = success(strong(FILE, &["--from-scan"], Some(&report)));
    assert_eq!(checked_report["targets"], 5);
    assert_eq!(proof["steps"][0]["monic_tower"][0]["reduce"], json!([5]));
    let cov = success(coverage(FILE, &[], None));
    assert_eq!(cov["statement"]["schema"], "dovod-coverage-bn254-v7");
    assert_eq!(success(coverage(FILE, &[], Some(&cov)))["complete"], true);
    let local = success(prove(FILE, &["--format", "json"]));
    let p = &local["outputs"][0]["proof"];
    assert_eq!(p["schema"], "dovod-local-bn254-v12");
    assert!(replay(FILE, p, LOCAL));
    for (field, val) in [
        ("reduction", json!([])),
        ("reduce", json!([])),
        ("reduce", json!([5, 5])),
        ("reduce", json!([3])),
        ("reduce", json!([0])),
        ("reduce", json!([999])),
        ("reduce", json!(null)),
    ] {
        let mut bad = p.clone();
        bad["steps"][0]["monic_tower"][0][field] = val;
        assert!(!replay(FILE, &bad, LOCAL));
    }
    let mut downgraded = p.clone();
    downgraded["schema"] = json!("dovod-local-bn254-v11");
    assert!(!replay(FILE, &downgraded, LOCAL));
    let public = success(scan(
        FILE,
        &["--no-refine", "--targets", "returns", "--fixed", "public"],
    ));
    assert_eq!(public["summary"]["unknown"], 1);
    // Make the second factor identical to the first. At x=0 both t=0
    // and t=1 satisfy the modified system. Keep opcode numbers intact.
    let a: Value = serde_json::from_slice(&std::fs::read(FILE).unwrap()).unwrap();
    let mut acir = Program::<F>::deserialize_program(
        &STANDARD.decode(a["bytecode"].as_str().unwrap()).unwrap(),
    )
    .unwrap();
    let Opcode::AssertZero(e) = &mut acir.functions[0].opcodes[4] else {
        unreachable!()
    };
    let Opcode::AssertZero(first) = &common().opcodes[1] else {
        unreachable!()
    };
    e.q_c = first.q_c;
    let changed = json!({"bytecode":STANDARD.encode(Program::serialize_program(&acir))});
    with_input(changed, |f| {
        let mut forged = p.clone();
        forged["artifact_sha256"] = json!(format!(
            "{:064x}",
            num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(f).unwrap()))
        ));
        assert!(!replay(f, &forged, LOCAL));
        reject(strong(f, &[], None));
        let r = success(scan(
            f,
            &["--no-refine", "--targets", "returns", "--local-proofs"],
        ));
        assert_eq!(r["summary"]["unknown"], 1);
    });
}

#[test]
fn monic_intersection_replays_in_dependencies_and_either_row_order() {
    for reverse in [false, true] {
        let mut c = common();
        if reverse {
            c.opcodes.reverse();
        }
        let parent = circuit(vec![call(1, 0, &[1])], &[1]);
        with_input(artifact(vec![parent, c]), |f| {
            let p = checked(f, &[]);
            assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v8");
            let r = success(prove(f, &["--shared"]));
            assert!(replay(f, &r, &[LOCAL, &["--from-prove"]].concat()));
            let mut bad = p.clone();
            bad["dependencies"][0][1][0]["monic_tower"][0]["reduce"] = json!([]);
            reject(strong(f, &[], Some(&bad)));
        });
    }
}

#[test]
fn monic_square_zero_upgrades_only_the_constrained_return() {
    let mut square = Expression::default();
    square.push_multiplication_term(F::one(), W(1), W(1));
    let c = circuit(vec![Opcode::AssertZero(square)], &[1, 2]);
    with_input(artifact(vec![c]), |f| {
        let out = prove(f, &["--format", "json"]);
        assert_eq!(out.status.code(), Some(2));
        let r: Value = serde_json::from_slice(&out.stdout).unwrap();
        assert_eq!(r["outputs"][1]["status"], "unknown");
        let p = &r["outputs"][0]["proof"];
        assert_eq!(p["steps"][0]["monic_tower"][0]["reduce"], json!([]));
        assert!(replay(f, p, LOCAL));
        assert!(!replay(f, p, &["--local", "--witness", "2"]));
        let mut old = p.clone();
        old["steps"][0]["monic_tower"][0]
            .as_object_mut()
            .unwrap()
            .remove("reduce");
        old["schema"] = json!("dovod-local-bn254-v11");
        assert!(!replay(f, &old, LOCAL));
        reject(strong(f, &[], None));
    });
}
