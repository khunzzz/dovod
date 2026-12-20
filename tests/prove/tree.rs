use super::*;
use sha2::{Digest, Sha256};
use std::process::Command;

fn edge(i: u32, j: u32, slope: F) -> Opcode<F> {
    let mut row = Expression::default();
    row.push_addition_term(slope, W(i));
    row.push_addition_term(-F::one(), W(j));
    if slope != F::one() {
        row.push_addition_term(F::one() - slope, W(0));
    }
    Opcode::AssertZero(row)
}

// All values can equal x. With unit slopes the common offset is free.
// One slope 2 with all the others 1 fixes the offset to zero.
fn ring(n: u32, closing: F) -> Circuit<F> {
    let mut ops = (1..n).map(|i| edge(i, i + 1, F::one())).collect::<Vec<_>>();
    ops.push(edge(n, 1, closing));
    circuit(ops, &[1])
}

fn bind(file: &str, rows: &[usize]) -> Value {
    let hash = num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
    json!({"schema":"dovod-local-bn254-v5","artifact_sha256":format!("{hash:064x}"),
           "program":0,"circuit":0,"fixed":"all-params","witness":1,"steps":[{"affine_tree":rows}]})
}

const CHECK: &[&str] = &["--local", "--witness", "1"];

#[test]
fn tree_replay_requires_a_connected_prefix_and_nonzero_closure() {
    for slope in [F::one(), F::from(2u32)] {
        with_input(artifact(vec![ring(5, slope)]), |file| {
            let valid = slope != F::one();
            let proof = bind(file, &[0, 1, 2, 3, 4]);
            assert_eq!(replay(file, &proof, CHECK), valid);
            let result = Command::new(super::super::BIN)
                .args(["proof", "create", file])
                .args(CHECK)
                .output()
                .unwrap();
            assert_eq!(result.status.success(), valid);
            if !valid {
                return;
            }
            for rows in [
                vec![0, 1, 2, 3],
                vec![0, 2, 1, 3, 4],
                vec![0, 1, 2, 3, 3],
                vec![0, 1, 2, 3, 9],
                vec![],
                vec![0, 1],
            ] {
                assert!(!replay(file, &bind(file, &rows), CHECK));
            }
            let mut bad = proof.clone();
            bad["schema"] = json!("dovod-local-bn254-v4");
            assert!(!replay(file, &bad, CHECK));
            bad = proof;
            bad["fixed"] = json!("public");
            assert!(!replay(
                file,
                &bad,
                &[CHECK, &["--fixed", "public"]].concat()
            ));
        });
    }
}

#[test]
fn tree_replay_recomputes_columns_from_the_actual_prefix() {
    for changed in 0..3 {
        let mut c = ring(4, F::from(2u32));
        let Opcode::AssertZero(e) = &mut c.opcodes[1] else {
            unreachable!()
        };
        match changed {
            0 => e.push_multiplication_term(F::one(), W(2), W(3)),
            1 => e.push_addition_term(-F::one(), W(2)),
            _ => e.push_addition_term(F::one(), W(9)),
        }
        with_input(artifact(vec![c]), |f| {
            assert!(!replay(f, &bind(f, &[0, 1, 2, 3]), CHECK))
        });
    }
}

#[test]
fn long_cycle_replays_beyond_the_pivot_limit() {
    let n = 8193;
    with_input(artifact(vec![ring(n, F::from(2u32))]), |file| {
        let r = Command::new(super::super::BIN)
            .args(["proof", "create", file])
            .args(CHECK)
            .output()
            .unwrap();
        assert!(r.status.success(), "{}", String::from_utf8_lossy(&r.stderr));
        let v: Value = serde_json::from_slice(&r.stdout).unwrap();
        assert_eq!(v["schema"], "dovod-local-bn254-v5");
        assert_eq!(v["steps"].as_array().unwrap().len(), 1);
        assert_eq!(
            v["steps"][0]["affine_tree"].as_array().unwrap().len(),
            n as usize
        );
        assert!(r.stdout.len() < 6 * n as usize);
        assert!(replay(file, &v, CHECK));
    });
}

#[test]
fn tree_version_follows_the_selected_prefix_and_its_dependencies() {
    let root = circuit(vec![call(1, 0, &[1])], &[0, 1]);
    with_input(artifact(vec![root, ring(65, F::from(2u32))]), |file| {
        for from_scan in [false, true] {
            let r = if from_scan {
                Command::new(super::super::BIN)
                    .args([
                        "scan",
                        file,
                        "--no-solve",
                        "--targets",
                        "returns",
                        "--format",
                        "json",
                        "--local-proofs",
                    ])
                    .output()
                    .unwrap()
            } else {
                prove(file, &["--shared"])
            };
            assert!(r.status.success());
            let mut v: Value = serde_json::from_slice(&r.stdout).unwrap();
            let flag = if from_scan {
                "--from-scan"
            } else {
                "--from-prove"
            };
            let shared = if from_scan {
                &mut v["local_proofs"]
            } else {
                &mut v
            };
            assert_eq!(
                shared["outputs"][0]["local_ref"]["schema"],
                "dovod-local-bn254-v3"
            );
            assert_eq!(
                shared["outputs"][1]["local_ref"]["schema"],
                "dovod-local-bn254-v5"
            );
            let args = ["--local", flag, "--witness", "1"];
            assert!(replay(file, &v, &args));
            let shared = if from_scan {
                &mut v["local_proofs"]
            } else {
                &mut v
            };
            let child = shared["nodes"]
                .as_array_mut()
                .unwrap()
                .iter_mut()
                .find(|row| row[1] == 1)
                .unwrap();
            child[2][0]["affine_tree"] = json!([0, 1, 2]);
            assert!(!replay(file, &v, &args));
            assert!(replay(file, &v, &["--local", flag, "--witness", "0"]));
        }
    });
}
