use super::*;

const FILE: &str = "examples/certificates/sign_product.json";
const LOCAL: &[&str] = &["--local", "--witness", "2"];

fn create(f: &str) -> Output {
    Command::new(super::super::super::BIN)
        .args(["proof", "create", f])
        .args(LOCAL)
        .output()
        .unwrap()
}

#[test]
fn tower_determines_the_product_but_neither_root() {
    let report = success(scan(FILE, &["--local-proofs", "--coverage-proofs"]));
    assert_eq!(report["summary"]["verified"], 1);
    assert_eq!(report["summary"]["unknown"], 4);
    let p = success(create(FILE));
    assert_eq!(p["schema"], "dovod-local-bn254-v10");
    assert_eq!(p["steps"], json!([{"quadratic_tower":[1,3,4,5,6]}]));
    assert!(replay(FILE, &p, LOCAL));
    assert!(replay(
        FILE,
        &report,
        &["--local", "--witness", "2", "--from-scan"]
    ));
    assert!(replay(
        FILE,
        &success(prove(FILE, &["--shared"])),
        &["--local", "--witness", "2", "--from-prove"]
    ));
    let partial = success(coverage(FILE, &[], None));
    assert_eq!(partial["statement"]["schema"], "dovod-coverage-bn254-v5");
    let r = success(coverage(FILE, &[], Some(&partial)));
    assert_eq!(r["covered"], json!([2]));
    assert_eq!(r["remaining"], json!([3, 4, 5, 6]));
    assert_eq!(r["complete"], false);
    reject(strong(FILE, &[], None));
    let mut forgery = partial;
    forgery["covered"] = json!([2, 3]);
    reject(coverage(FILE, &[], Some(&forgery)));
    let public = success(scan(
        FILE,
        &[
            "--fixed",
            "public",
            "--targets",
            "returns",
            "--local-proofs",
        ],
    ));
    assert_eq!(public["summary"]["verified"], 0);
    for lemmas in [
        "linear,guarded,condzero,single,euclid,blackbox,packing,partition",
        "tower",
    ] {
        let r = success(
            Command::new(super::super::super::BIN)
                .env("DOVOD_LEMMAS", lemmas)
                .args([
                    "scan",
                    FILE,
                    "--no-solve",
                    "--targets",
                    "returns",
                    "--format",
                    "json",
                ])
                .output()
                .unwrap(),
        );
        assert_eq!(r["summary"]["verified"], usize::from(lemmas == "tower"));
    }
}

#[test]
fn tower_reconstructs_the_rows_and_rejects_rebound_coefficients() {
    let p = success(create(FILE));
    let mut other = p.clone();
    other["steps"][0]["quadratic_tower"] = json!([3, 1, 5, 4, 6]);
    assert!(replay(FILE, &other, LOCAL));
    for rows in [
        json!([]),
        json!([0, 3, 4, 5, 6]),
        json!([1, 4, 5, 6]),
        json!([1, 3, 5, 5, 6]),
        json!([1, 3, 6, 4, 5]),
        json!([1, 3, 4, 5]),
        json!([1, 3, 4, 5, 6, 999]),
    ] {
        let mut bad = p.clone();
        bad["steps"][0]["quadratic_tower"] = rows;
        assert!(!replay(FILE, &bad, LOCAL));
    }
    let mut old = p.clone();
    old["schema"] = json!("dovod-local-bn254-v9");
    assert!(!replay(FILE, &old, LOCAL));
    let raw: Value = serde_json::from_slice(&std::fs::read(FILE).unwrap()).unwrap();
    let data = STANDARD.decode(raw["bytecode"].as_str().unwrap()).unwrap();
    let mut program = Program::<F>::deserialize_program(&data).unwrap();
    let Opcode::AssertZero(e) = &mut program.functions[0].opcodes[4] else {
        unreachable!()
    };
    e.q_c += F::one();
    with_input(
        json!({"bytecode":STANDARD.encode(Program::serialize_program(&program))}),
        |f| {
            let mut forged = p.clone();
            forged["artifact_sha256"] = json!(format!(
                "{:064x}",
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(f).unwrap()))
            ));
            assert!(!replay(f, &forged, LOCAL));
            reject(create(f));
            let report = success(scan(f, &["--targets", "returns"]));
            assert_eq!(report["summary"]["verified"], 0);
        },
    );
}

#[test]
fn tower_does_not_identify_independent_roots_of_the_same_equation() {
    // Each root may independently be x or -x, even though their squares agree.
    let mut ops = Vec::new();
    for w in [1, 3] {
        let mut e = Expression::default();
        e.push_multiplication_term(F::one(), W(w), W(w));
        e.push_multiplication_term(-F::one(), W(0), W(0));
        ops.push(Opcode::AssertZero(e));
    }
    let mut out = Expression::default();
    out.push_multiplication_term(F::one(), W(1), W(3));
    out.push_addition_term(-F::one(), W(2));
    ops.push(Opcode::AssertZero(out));
    with_input(artifact(vec![circuit(ops, &[2])]), |f| {
        reject(create(f));
        assert_eq!(
            success(scan(f, &["--targets", "returns"]))["summary"]["verified"],
            0
        );
    });
}
