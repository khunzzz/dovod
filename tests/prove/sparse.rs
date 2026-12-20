use super::*;
use sha2::{Digest, Sha256};
use std::process::Command;

fn equation(terms: &[(i32, u32)]) -> Opcode<F> {
    let mut row = Expression::default();
    for &(k, w) in terms {
        let v = F::from(k.unsigned_abs());
        row.push_addition_term(if k < 0 { -v } else { v }, W(w));
    }
    Opcode::AssertZero(row)
}

// 3*a_i = x + a_{i-1} + a_{i+1} on a cycle. With diagonal 2 and
// no x contribution any constant vector is a solution.
fn band(n: u32, diagonal: i32) -> Circuit<F> {
    let mut ops = Vec::new();
    for i in 1..=n {
        let before = if i == 1 { n } else { i - 1 };
        let after = i % n + 1;
        ops.push(equation(&[
            (diagonal, i),
            (-1, before),
            (-1, after),
            (2 - diagonal, 0),
        ]));
    }
    circuit(ops, &[1])
}

fn checked(file: &str) -> Value {
    let r = Command::new(super::super::BIN)
        .args(["proof", "create", file, "--local", "--witness", "1"])
        .output()
        .unwrap();
    assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
    let proof: Value = serde_json::from_slice(&r.stdout).unwrap();
    assert!(replay(file, &proof, &["--local", "--witness", "1"]));
    proof
}

#[test]
fn sparse_rank_intervals_are_bound_to_actual_acir_rows() {
    let original = band(128, 3);
    with_input(artifact(vec![original.clone()]), |file| {
        let proof = checked(file);
        assert_eq!(proof["schema"], "dovod-local-bn254-v6");
        assert_eq!(proof["steps"], json!([{"sparse_rank":[[0,128]]}]));
        let args = ["--local", "--witness", "1"];
        for rows in [
            json!([]),
            json!([[0, 0]]),
            json!([[0, 127]]),
            json!([[1, 128]]),
            json!([[0, 129]]),
            json!([[0, 5], [5, 128]]),
            json!([[0, 7], [6, 128]]),
            json!([[10, 128], [0, 9]]),
            json!([[0, usize::MAX]]),
        ] {
            let mut bad = proof.clone();
            bad["steps"][0]["sparse_rank"] = rows;
            assert!(!replay(file, &bad, &args), "{bad}");
        }
        let mut bad = proof.clone();
        bad["schema"] = json!("dovod-local-bn254-v5");
        assert!(!replay(file, &bad, &args));
        let mut bad = proof.clone();
        bad["fixed"] = json!("public");
        assert!(!replay(
            file,
            &bad,
            &["--local", "--witness", "1", "--fixed", "public"]
        ));

        let mut product = original.clone();
        let Opcode::AssertZero(row) = &mut product.opcodes[27] else {
            unreachable!()
        };
        row.push_multiplication_term(F::one(), W(1), W(3));
        for other in [band(128, 2), product] {
            with_input(artifact(vec![other]), |f| {
                let mut forged = proof.clone();
                let hash =
                    num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(f).unwrap()));
                forged["artifact_sha256"] = json!(format!("{hash:064x}"));
                assert!(!replay(f, &forged, &args));
            });
        }
    });
}

#[test]
fn sparse_rank_keeps_free_coordinates_and_excludes_non_rows() {
    let mut c = band(96, 3);
    // u+v=a1 fixes only the sum. Include a non-affine operation unrelated
    // to the component in the middle of the original opcode order.
    c.opcodes.push(equation(&[(1, 97), (1, 98), (-1, 1)]));
    let mut other = Expression::default();
    other.push_multiplication_term(F::one(), W(99), W(100));
    c.opcodes.insert(30, Opcode::AssertZero(other));
    c.return_values = PublicInputs([W(0), W(1), W(97), W(98)].into());
    with_input(artifact(vec![c]), |f| {
        let proof = checked(f);
        assert_eq!(proof["steps"], json!([{"sparse_rank":[[0,30],[31,98]]}]));
        for w in [97, 98] {
            let mut bad = proof.clone();
            bad["witness"] = json!(w);
            assert!(!replay(f, &bad, &["--local", "--witness", &w.to_string()]));
        }
        for option in [vec![], vec!["--local-proofs"]] {
            let r = Command::new(super::super::BIN)
                .args([
                    "scan",
                    f,
                    "--format",
                    "json",
                    "--targets",
                    "returns",
                    "--no-solve",
                ])
                .args(&option)
                .output()
                .unwrap();
            assert!(r.status.success());
            let v: Value = serde_json::from_slice(&r.stdout).unwrap();
            assert_eq!(v["summary"]["verified"], 2);
            assert_eq!(v["summary"]["unknown"], 2);
            if !option.is_empty() {
                let outputs = &v["local_proofs"]["outputs"];
                assert_eq!(outputs[0]["local_ref"]["schema"], "dovod-local-bn254-v1");
                assert_eq!(outputs[1]["local_ref"]["schema"], "dovod-local-bn254-v6");
                assert!(replay(f, &v, &["--local", "--from-scan", "--witness", "1"]));
            }
        }
    });
}

#[test]
fn sparse_rank_dependencies_keep_the_version_of_each_prefix() {
    let root = circuit(vec![call(1, 0, &[1])], &[0, 1]);
    with_input(artifact(vec![root, band(80, 3)]), |f| {
        let r = prove(f, &["--shared"]);
        assert!(r.status.success());
        let mut value: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert_eq!(
            value["outputs"][0]["local_ref"]["schema"],
            "dovod-local-bn254-v3"
        );
        assert_eq!(
            value["outputs"][1]["local_ref"]["schema"],
            "dovod-local-bn254-v6"
        );
        let args = ["--local", "--from-prove", "--witness", "1"];
        assert!(replay(f, &value, &args));
        value["nodes"][0][2][0]["sparse_rank"] = json!([[0, 78]]);
        assert!(!replay(f, &value, &args));
        assert!(replay(
            f,
            &value,
            &["--local", "--from-prove", "--witness", "0"]
        ));
    });
}
