use super::*;
use acir::circuit::opcodes::{BlockId, BlockType};
use sha2::{Digest, Sha256};
use std::io::Write;
use std::process::{Command, Output, Stdio};

fn strong(file: &str, args: &[&str], supplied: Option<&Value>) -> Output {
    function_proof("strong", file, args, supplied)
}

fn coverage(file: &str, args: &[&str], supplied: Option<&Value>) -> Output {
    function_proof("coverage", file, args, supplied)
}

fn function_proof(mode: &str, file: &str, args: &[&str], supplied: Option<&Value>) -> Output {
    let mut cmd = Command::new(super::super::BIN);
    cmd.args(["proof", mode, file]).args(args);
    let Some(proof) = supplied else {
        return cmd.output().unwrap();
    };
    let mut child = cmd
        .args(["--verify", "-"])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let sent = child
        .stdin
        .take()
        .unwrap()
        .write_all(proof.to_string().as_bytes());
    let out = child.wait_with_output().unwrap();
    // An invalid specification can be rejected before the proof is read.
    if let Err(e) = sent {
        assert_eq!(e.kind(), std::io::ErrorKind::BrokenPipe);
        assert_eq!(out.status.code(), Some(1), "{out:?}");
    }
    out
}

fn success(out: Output) -> Value {
    assert!(
        out.status.success(),
        "{}",
        String::from_utf8_lossy(&out.stderr)
    );
    serde_json::from_slice(&out.stdout).unwrap()
}

fn reject(out: Output) {
    assert_eq!(out.status.code(), Some(1), "{out:?}");
    assert!(out.stdout.is_empty());
}

fn checked(f: &str, args: &[&str]) -> Value {
    let proof = success(strong(f, args, None));
    let receipt = success(strong(f, args, Some(&proof)));
    assert_eq!(receipt["classification"], "strong_determinism");
    assert_eq!(receipt["status"], "verified");
    assert_eq!(receipt["statement"], proof["statement"]);
    assert_eq!(
        receipt["targets"].as_u64().unwrap(),
        proof["statement"]["outputs"].as_u64().unwrap()
            + proof["statement"]["intermediates"].as_u64().unwrap()
    );
    proof
}

#[test]
fn large_function_limits_are_opt_in_and_bind_identical_bytes() {
    let mut json = artifact(vec![circuit(vec![add(0, 1)], &[1])]);
    let size = serde_json::to_vec(&json!({"bytecode":json["bytecode"],"padding":""}))
        .unwrap()
        .len();
    json["padding"] = json!(" ".repeat(8 * 1024 * 1024 - size));
    let mut original = Value::Null;
    with_input(json.clone(), |f| {
        original = success(coverage(f, &[], None));
        assert_eq!(original, success(coverage(f, &["--large"], None)));
        success(coverage(f, &["--large"], Some(&original)));
    });
    json["padding"] = json!(" ".repeat(8 * 1024 * 1024 - size + 1));
    with_input(json.clone(), |f| {
        reject(coverage(f, &[], None));
        reject(strong(f, &[], None));
        reject(coverage(f, &["--large"], Some(&original)));
        let p = success(coverage(f, &["--large"], None));
        assert_eq!(p["covered"], original["covered"]);
        assert_eq!(p["steps"], original["steps"]);
        reject(coverage(f, &[], Some(&p)));
        success(coverage(f, &["--large"], Some(&p)));
        checked(f, &["--large"]);
    });
    json["padding"] = json!(" ".repeat(16 * 1024 * 1024 - size + 1));
    with_input(json, |f| reject(coverage(f, &["--large"], None)));
}

#[test]
fn strong_replay_requires_every_coordinate_even_after_the_return() {
    // w1 is determined immediately. w2 is unrelated to the return.
    let a = circuit(vec![add(0, 1), add(0, 2)], &[1]);
    with_input(artifact(vec![a.clone()]), |file| {
        let p = checked(file, &[]);
        assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v1");
        assert_eq!(p["statement"]["outputs"], 1);
        assert_eq!(p["statement"]["intermediates"], 1);
        assert_eq!(p["steps"].as_array().unwrap().len(), 2);
        // Replay is independent of the order selected by the search.
        let mut other = p.clone();
        other["steps"] = json!([[1], [0]]);
        success(strong(file, &[], Some(&other)));
        for steps in [
            json!([[0]]),
            json!([[1]]),
            json!([[0], [0]]),
            json!([[0], [1], [2]]),
        ] {
            other["steps"] = steps;
            reject(strong(file, &[], Some(&other)));
        }
        for (field, value) in [
            ("intermediates", json!(0)),
            ("outputs", json!(2)),
            ("fixed", json!("public")),
            ("schema", json!("dovod-local-bn254-v6")),
            ("program", json!(1)),
            ("circuit", json!(1)),
            ("artifact_sha256", json!("0")),
            ("witness", json!(1)),
        ] {
            let mut bad = p.clone();
            bad["statement"][field] = value;
            reject(strong(file, &[], Some(&bad)));
        }
        assert!(!replay(file, &p, &["--local", "--witness", "1"]));
        // Preserve the number and names of all targets but replace the last
        // equation with w2*(w2-1)=0. Rebind the hash to force arithmetic replay.
        let mut changed = a.clone();
        let mut bit = Expression::default();
        bit.push_multiplication_term(F::one(), W(2), W(2));
        bit.push_addition_term(-F::one(), W(2));
        changed.opcodes[1] = Opcode::AssertZero(bit);
        with_input(artifact(vec![changed]), |free| {
            let mut forged = p.clone();
            forged["statement"]["artifact_sha256"] = json!(format!(
                "{:064x}",
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(free).unwrap()))
            ));
            reject(strong(free, &[], None));
            reject(strong(free, &[], Some(&forged)));
            let weak = success(
                Command::new(super::super::BIN)
                    .args(["proof", "create", free, "--local", "--witness", "1"])
                    .output()
                    .unwrap(),
            );
            assert!(replay(free, &weak, &["--local", "--witness", "1"]));
            reject(strong(free, &[], Some(&weak)));
        });
    });
}

#[test]
fn strong_inventory_includes_return_data_and_excludes_empty_goals() {
    let data = Opcode::MemoryInit {
        block_id: BlockId::new(0),
        block_type: BlockType::ReturnData,
        init: vec![W(0), W(1), W(1)],
    };
    with_input(artifact(vec![circuit(vec![add(0, 1), data], &[])]), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["statement"]["outputs"], 2);
        assert_eq!(p["statement"]["intermediates"], 0);
        assert_eq!(p["steps"], json!([[0]]));
    });
    with_input(artifact(vec![circuit(vec![], &[])]), |f| {
        reject(strong(f, &[], None))
    });
    with_input(artifact(vec![circuit(vec![], &[0])]), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["steps"], json!([]));
    });
    with_input(artifact(vec![circuit(vec![add(0, 17)], &[])]), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["statement"]["outputs"], 0);
        assert_eq!(p["statement"]["intermediates"], 1);
    });
}

#[test]
fn strong_scope_is_one_definition_and_checks_call_dependencies() {
    // The parent uses a determined child result. A free child-internal bit
    // remains outside the parent's witness set.
    let mut bit = Expression::default();
    bit.push_multiplication_term(F::one(), W(4), W(4));
    bit.push_addition_term(-F::one(), W(4));
    let parent = circuit(vec![call(1, 0, &[2]), add(2, 1)], &[1]);
    let child = circuit(vec![add(0, 1), Opcode::AssertZero(bit)], &[1]);
    let extra = circuit(vec![add(0, 1)], &[1]);
    with_input(artifact(vec![parent, child, extra]), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["dependencies"], json!([[1, [[0]]]]));
        reject(strong(f, &["--circuit", "1"], None));
        reject(strong(f, &["--circuit", "2"], Some(&p)));
        let dep = &p["dependencies"][0];
        for deps in [
            json!([]),
            json!([[1, []]]),
            json!([dep, [2, [[0]]]]),
            json!([dep, dep]),
        ] {
            let mut bad = p.clone();
            bad["dependencies"] = deps;
            reject(strong(f, &[], Some(&bad)));
        }
    });
}

#[test]
fn strong_contract_binds_program_and_sparse_step() {
    let n = 129;
    let ops = (1..=n)
        .map(|w| {
            let mut e = Expression::default();
            for (k, v) in [
                (F::from(3u32), w),
                (-F::one(), if w == 1 { n } else { w - 1 }),
                (-F::one(), w % n + 1),
                (-F::one(), 0),
            ] {
                e.push_addition_term(k, W(v));
            }
            Opcode::AssertZero(e)
        })
        .collect();
    let a = artifact(vec![circuit(ops, &[1])]);
    with_input(json!({"functions":[a,a]}), |f| {
        let p = checked(f, &["--program", "1"]);
        assert_eq!(p["statement"]["intermediates"], n - 1);
        assert_eq!(p["steps"], json!([{"sparse_rank":[[0,n]]}]));
        reject(strong(f, &[], Some(&p)));
        let mut bad = p.clone();
        bad["steps"][0]["sparse_rank"] = json!([[1, n]]);
        reject(strong(f, &["--program", "1"], Some(&bad)));
    });
}

#[test]
fn strong_does_not_infer_intermediates_from_a_joint_return() {
    let f = "examples/certificates/joint_call.json";
    let args = ["--local", "--witness", "1"];
    let p = success(
        Command::new(super::super::BIN)
            .args(["proof", "create", f])
            .args(args)
            .output()
            .unwrap(),
    );
    assert!(replay(f, &p, &args));
    let forged = json!({
        "statement": {
            "schema":"dovod-strong-bn254-v1", "artifact_sha256":p["artifact_sha256"],
            "program":0, "circuit":0, "fixed":"all-params", "outputs":1, "intermediates":3
        },
        "steps":p["steps"]
    });
    reject(strong(f, &[], None));
    let rejected = strong(f, &[], Some(&forged));
    assert!(String::from_utf8_lossy(&rejected.stderr).contains("established 1 of 4 targets"));
    reject(rejected);
}

fn scan(file: &str, extra: &[&str]) -> Output {
    Command::new(super::super::BIN)
        .args(["scan", file, "--no-solve", "--format", "json"])
        .args(extra)
        .output()
        .unwrap()
}

#[test]
fn strong_scan_replays_an_entire_function_and_ignores_reported_verdicts() {
    let file = "examples/certificates/identity_store.json";
    let before = success(scan(file, &[]));
    assert_eq!(before["schema_version"], 3);
    assert!(before.get("strong_proofs").is_none());
    assert_eq!(before["summary"]["unknown"], 2);
    let mut report = success(scan(file, &["--strong-proofs"]));
    assert_eq!(report["schema_version"], 11);
    assert_eq!(report["summary"]["verified"], 8);
    assert_eq!(report["strong_proofs"], json!([checked(file, &[])]));
    let root = &report["programs"][0]["circuits"][0];
    assert_eq!(root["classification"], "strong_determinism");
    let decided: Vec<_> = root["targets"]
        .as_array()
        .unwrap()
        .iter()
        .filter(|t| t["decided_by"] == "strong_proof")
        .collect();
    assert_eq!(decided.len(), 2);
    assert!(decided.iter().any(|t| t["category"] == "output"));
    assert!(decided.iter().any(|t| t["category"] == "intermediate"));
    let check = |doc: &Value| strong(file, &["--from-scan"], Some(doc));
    success(check(&report));
    // Only the requested proof is attested. The report isn't a premise.
    report["programs"] = json!([]);
    report["summary"] = json!({"targets":0,"verified":0});
    success(check(&report));
    for (field, val) in [
        ("schema_version", json!(10)),
        ("fixed_mode", json!("public")),
        ("target_mode", json!("returns")),
        ("strong_proofs", json!([])),
        (
            "strong_proofs",
            json!([report["strong_proofs"][0], report["strong_proofs"][0]]),
        ),
    ] {
        let mut bad = report.clone();
        bad[field] = val;
        reject(check(&bad));
    }
    report["strong_proofs"][0]["steps"] = json!([]);
    reject(check(&report));
}

#[test]
fn strong_scan_never_converts_an_empty_or_partial_proof() {
    let file = "examples/certificates/joint_call.json";
    let report = success(scan(file, &["--strong-proofs"]));
    assert_eq!(report["strong_proofs"], json!([]));
    assert_eq!(report["summary"], success(scan(file, &[]))["summary"]);
    reject(strong(file, &["--from-scan"], Some(&report)));
    with_input(artifact(vec![circuit(vec![], &[])]), |f| {
        let report = success(scan(f, &["--strong-proofs"]));
        assert_eq!(report["summary"]["targets"], 0);
        assert_eq!(report["strong_proofs"], json!([]));
    });
    for options in [
        vec!["--fixed", "public"],
        vec!["--targets", "returns"],
        vec!["--summary-only"],
        vec!["--quadratic-proof"],
    ] {
        let out = scan(file, &[&["--strong-proofs"][..], &options].concat());
        assert!(!out.status.success());
        assert!(out.stdout.is_empty());
    }
}

#[test]
fn strong_scan_keeps_child_return_prefix_separate() {
    let root = circuit(vec![call(1, 0, &[1])], &[1]);
    let child = circuit(vec![add(0, 1), add(0, 2)], &[1]);
    with_input(artifact(vec![root, child]), |f| {
        let report = success(scan(f, &["--strong-proofs"]));
        let proofs = &report["strong_proofs"];
        assert_eq!(proofs.as_array().unwrap().len(), 2);
        assert_eq!(proofs[0]["dependencies"], json!([[1, [[0]]]]));
        assert_eq!(proofs[1]["steps"].as_array().unwrap().len(), 2);
        for id in ["0", "1"] {
            success(strong(f, &["--from-scan", "--circuit", id], Some(&report)));
        }
        let mut bad = report.clone();
        bad["strong_proofs"][0]["dependencies"][0][1] = proofs[1]["steps"].clone();
        reject(strong(f, &["--from-scan"], Some(&bad)));
        success(strong(f, &["--from-scan", "--circuit", "1"], Some(&bad)));
    });
}

#[test]
fn combined_scan_keeps_return_evidence_without_promoting_a_free_bit() {
    let args = ["--strong-proofs", "--local-proofs"];
    let file = "examples/certificates/joint_call.json";
    let mut report = success(scan(file, &args));
    assert_eq!(report["schema_version"], 11);
    assert_eq!(report["strong_proofs"], json!([]));
    let main = &report["programs"][0]["circuits"][0];
    assert_eq!(main["classification"], "indeterminate");
    assert_eq!(main["variables"]["outputs"]["verified"], 1);
    let weak = ["--local", "--from-scan", "--witness", "1"];
    assert!(replay(file, &report, &weak));
    reject(strong(file, &["--from-scan"], Some(&report)));
    report["fixed_mode"] = json!("public");
    assert!(!replay(file, &report, &weak));
    let file = "examples/certificates/coupled.json";
    let report = success(scan(file, &args));
    assert!(replay(file, &report, &weak));
    success(strong(file, &["--from-scan"], Some(&report)));
}

#[test]
fn strong_and_return_scopes_match_all_signed_two_by_two_systems() {
    // M (w1,w2)^T = 0, w2 is a bit. The zero vector always works.
    // A nonzero kernel vector with w2 != 0 can be scaled to w2 = 1.
    // Thus full uniqueness is equivalent to det(M) != 0. If singular,
    // just w1 is unique iff the first column alone is nonzero.
    let mut functions = Vec::new();
    let mut expected = Vec::new();
    for mut code in 0..81 {
        let [a, b, c, d] = std::array::from_fn(|_| {
            let k = code % 3 - 1;
            code /= 3;
            k
        });
        let row = |x, y| {
            let mut e = Expression::default();
            for (k, w) in [(x, W(1)), (y, W(2))] {
                if k != 0 {
                    e.push_addition_term(if k == 1 { F::one() } else { -F::one() }, w);
                }
            }
            Opcode::AssertZero(e)
        };
        let mut bit = Expression::default();
        bit.push_multiplication_term(F::one(), W(2), W(2));
        bit.push_addition_term(-F::one(), W(2));
        let mut program = artifact(vec![circuit(
            vec![row(a, b), row(c, d), Opcode::AssertZero(bit)],
            &[1],
        )]);
        program["name"] = json!(format!("case_{}", functions.len()));
        functions.push(program);
        let full = a * d != b * c;
        expected.push((full, full || (b == 0 && d == 0 && (a != 0 || c != 0))));
    }
    with_input(json!({"name":"systems","functions":functions}), |f| {
        let report = success(scan(f, &["--strong-proofs", "--local-proofs"]));
        let get_programs = |proofs: &Value, full: bool| {
            proofs
                .as_array()
                .unwrap()
                .iter()
                .map(|p| {
                    let s = if full { &p["statement"] } else { p };
                    s["program"].as_u64().unwrap() as usize
                })
                .collect::<std::collections::BTreeSet<_>>()
        };
        let strong_ids = get_programs(&report["strong_proofs"], true);
        let weak_ids = get_programs(&report["local_proofs"]["outputs"], false);
        for (i, (full, weak)) in expected.into_iter().enumerate() {
            assert_eq!(strong_ids.contains(&i), full, "strong case {i}");
            assert_eq!(weak_ids.contains(&i), weak, "return case {i}");
            let circuit = &report["programs"][i]["circuits"][0];
            assert_eq!(circuit["targets"].as_array().unwrap().len(), 2);
            assert_eq!(
                circuit["classification"] == "strong_determinism",
                full,
                "classification {i}"
            );
        }
        assert_eq!(strong_ids.len(), 48);
        assert_eq!(weak_ids.len(), 56);
    });
}

// L = x - 2y + 3. Use unrelated row scales, swap the product operands
// and change the term order. z is a bit by implication, not by annotation.
fn affine_test(shift: u32, anchor: bool) -> Circuit<F> {
    let mut e = Expression {
        q_c: F::from(7u128),
        ..Default::default()
    };
    let f = |n: u32| F::from(u128::from(n));
    e.push_multiplication_term(f(3), W(0), W(3));
    e.push_multiplication_term(-f(6), W(3), W(1));
    e.push_addition_term(-f(7), W(2));
    e.push_addition_term(f(9), W(3));
    let mut g = Expression::default();
    g.push_multiplication_term(f(10), W(1), W(2));
    g.push_multiplication_term(-f(5), W(2), W(0));
    g.push_addition_term(-f(5 * shift), W(2));
    let mut ops = vec![Opcode::AssertZero(e), Opcode::AssertZero(g), add(2, 4)];
    if anchor {
        // z*(h-5) = 0 pins h only when L is zero.
        let mut a = Expression::default();
        a.push_multiplication_term(f(2), W(3), W(2));
        a.push_addition_term(-f(10), W(2));
        ops.push(Opcode::AssertZero(a));
    }
    let mut c = circuit(ops, &[4]);
    c.private_parameters.insert(W(1));
    c
}

#[test]
fn coverage_affine_indicator_distinguishes_the_free_and_anchored_branches() {
    with_input(artifact(vec![affine_test(3, false)]), |f| {
        let p = success(coverage(f, &["--witness", "2"], None));
        assert_eq!(p["covered"], json!([2, 4]));
        assert_eq!(p["steps"], json!([{"indicator":0},[2]]));
        let receipt = success(coverage(f, &["--witness", "4"], Some(&p)));
        assert_eq!(receipt["remaining"], json!([3]));
        assert_eq!(receipt["complete"], false);
        assert!(receipt.get("classification").is_none());
        reject(strong(f, &[], None));
        reject(strong(f, &[], Some(&p)));
        for w in ["0", "1", "3", "5"] {
            reject(coverage(f, &["--witness", w], None));
            reject(coverage(f, &["--witness", w], Some(&p)));
        }
        let mut forge = p.clone();
        for list in [
            json!([2, 3]),
            json!([2, 3, 4]),
            json!([4, 2]),
            json!([2, 2, 4]),
            json!([2]),
            json!([]),
        ] {
            forge["covered"] = list;
            reject(coverage(f, &[], Some(&forge)));
        }
        let mut forge = p.clone();
        forge["steps"][0]["indicator"] = json!(1);
        reject(coverage(f, &[], Some(&forge)));
        // A shorter prefix can establish a smaller set, never the missing output.
        let mut prefix = p.clone();
        prefix["steps"] = json!([{"indicator":0}]);
        prefix["covered"] = json!([2]);
        success(coverage(f, &["--witness", "2"], Some(&prefix)));
        reject(coverage(f, &["--witness", "4"], Some(&prefix)));
        // A different affine offset invalidates the proof even if the
        // statement hash has been recomputed by the producer.
        with_input(artifact(vec![affine_test(4, false)]), |other| {
            let mut altered = p.clone();
            altered["statement"]["artifact_sha256"] = json!(format!(
                "{:064x}",
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(other).unwrap()))
            ));
            reject(coverage(other, &[], Some(&altered)));
            reject(coverage(other, &[], None));
        });
        let mut unknown = affine_test(3, false);
        unknown.private_parameters.remove(&W(1));
        with_input(artifact(vec![unknown]), |other| {
            reject(coverage(other, &[], None))
        });
    });
    with_input(artifact(vec![affine_test(3, true)]), |f| {
        let p = success(coverage(f, &["--witness", "3"], None));
        assert_eq!(p["covered"], json!([2, 3, 4]));
        let receipt = success(coverage(f, &[], Some(&p)));
        assert_eq!(receipt["complete"], true);
        assert_eq!(receipt["remaining"], json!([]));
        let full = checked(f, &[]);
        assert_eq!(full["steps"], p["steps"]);
        assert_eq!(full["statement"]["schema"], "dovod-strong-bn254-v2");
        reject(coverage(f, &[], Some(&full)));
        let mut old = full;
        old["statement"]["schema"] = json!("dovod-strong-bn254-v1");
        reject(strong(f, &[], Some(&old)));
        let r = success(scan(f, &["--strong-proofs"]));
        assert_eq!(r["summary"]["verified"], 3);
        success(strong(f, &["--from-scan"], Some(&r)));
    });
}

#[test]
fn coverage_scan_requires_exact_replay_even_with_a_forged_summary() {
    with_input(artifact(vec![affine_test(3, false)]), |f| {
        let mut report = success(scan(f, &["--coverage-proofs", "--local-proofs"]));
        assert_eq!(report["schema_version"], 12);
        assert!(report.get("strong_proofs").is_none());
        assert_eq!(
            report["coverage_proofs"],
            json!([success(coverage(f, &[], None))])
        );
        assert_eq!(report["summary"]["verified"], 2);
        let check = |doc: &Value, w: &str| coverage(f, &["--from-scan", "--witness", w], Some(doc));
        success(check(&report, "4"));
        reject(strong(f, &["--from-scan"], Some(&report)));
        report["summary"]["verified"] = json!(3);
        report["programs"] = json!([]);
        reject(check(&report, "3"));
        success(check(&report, "2"));
        let p = report["coverage_proofs"][0].clone();
        for (k, v) in [
            ("schema_version", json!(11)),
            ("target_mode", json!("returns")),
            ("fixed_mode", json!("public")),
            ("coverage_proofs", json!([])),
            ("coverage_proofs", json!([p, p])),
        ] {
            let mut forged = report.clone();
            forged[k] = v;
            reject(check(&forged, "2"));
        }
        report["coverage_proofs"][0]["covered"] = json!([2, 3, 4]);
        reject(check(&report, "3"));
    });
    let f = "examples/certificates/joint_call.json";
    let report = success(scan(f, &["--coverage-proofs", "--local-proofs"]));
    assert!(replay(
        f,
        &report,
        &["--local", "--from-scan", "--witness", "1"]
    ));
    success(coverage(
        f,
        &["--from-scan", "--witness", "1"],
        Some(&report),
    ));
    for args in [
        vec!["--fixed", "public"],
        vec!["--targets", "returns"],
        vec!["--strong-proofs"],
        vec!["--summary-only"],
    ] {
        assert!(
            !scan(f, &[&["--coverage-proofs"][..], &args].concat())
                .status
                .success()
        );
    }
}

#[test]
fn coverage_has_no_vacuous_proof_and_binds_an_exact_child_definition() {
    for c in [circuit(vec![], &[]), circuit(vec![], &[1])] {
        with_input(artifact(vec![c]), |f| {
            reject(coverage(f, &[], None));
            assert_eq!(
                success(scan(f, &["--coverage-proofs"]))["coverage_proofs"],
                json!([])
            );
        });
    }
    let parent = circuit(vec![call(1, 0, &[1])], &[1]);
    let child = circuit(vec![add(0, 1), add(2, 3)], &[1]);
    with_input(artifact(vec![parent, child]), |f| {
        let report = success(scan(f, &["--coverage-proofs"]));
        let args = ["--from-scan", "--circuit", "1"];
        let receipt = success(coverage(f, &args, Some(&report)));
        assert_eq!(receipt["covered"], json!([1]));
        assert_eq!(receipt["remaining"], json!([2, 3]));
        let top = success(coverage(f, &["--from-scan"], Some(&report)));
        assert_eq!(top["complete"], true);
        assert_eq!(top["dependencies"], 1);
        let mut forged = report;
        forged["coverage_proofs"][0]["dependencies"] = json!([]);
        reject(coverage(f, &["--from-scan"], Some(&forged)));
        success(coverage(f, &args, Some(&forged)));
    });
}

#[test]
fn coverage_can_use_independent_equalities_beside_an_opaque_relation() {
    // The free last argument leaves the call opaque.
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    let op = Opcode::BlackBoxFuncCall(BlackBoxFuncCall::Blake3 {
        inputs: vec![FunctionInput::Witness(W(0)), FunctionInput::Witness(W(35))],
        outputs: Box::new(std::array::from_fn(|i| W(i as u32 + 2))),
    });
    let c = circuit(vec![add(0, 1), op, add(2, 34)], &[1, 34]);
    with_input(artifact(vec![c]), |f| {
        let p = success(coverage(f, &[], None));
        let r = success(coverage(f, &[], Some(&p)));
        assert_eq!(r["omitted_black_boxes"], json!([1]));
        assert_eq!(r["covered"], json!([1]));
        assert_eq!(r["remaining"], json!((2..=35).collect::<Vec<_>>()));
        reject(coverage(f, &["--witness", "34"], Some(&p)));
        let mut fake = p;
        fake["steps"] = json!([[0], [1], [2]]);
        reject(coverage(f, &[], Some(&fake)));
        reject(strong(f, &[], None));
    });
}

#[test]
fn coverage_cast_keeps_the_hint_open_and_replays_both_kinds_of_evidence() {
    let f = "examples/certificates/cast_u8.json";
    let r = success(scan(f, &["--coverage-proofs", "--local-proofs"]));
    assert_eq!(r["summary"]["targets"], 6);
    assert_eq!(r["summary"]["verified"], 5);
    assert_eq!(r["summary"]["unknown"], 1);
    let p = &r["coverage_proofs"][0];
    assert_eq!(p["covered"], json!([1, 2, 3, 4, 6]));
    assert!(
        p["steps"]
            .as_array()
            .unwrap()
            .contains(&json!({"indicator":7}))
    );
    let t = &r["programs"][0]["circuits"][0]["targets"];
    assert_eq!(
        t.as_array()
            .unwrap()
            .iter()
            .find(|t| t["witness_index"] == 5)
            .unwrap()["status"],
        "unknown"
    );
    let receipt = success(coverage(f, &["--from-scan", "--witness", "6"], Some(&r)));
    assert_eq!(receipt["remaining"], json!([5]));
    assert_eq!(receipt["omitted_black_boxes"], json!([]));
    reject(coverage(f, &["--from-scan", "--witness", "5"], Some(&r)));
    assert!(replay(f, &r, &["--local", "--from-scan", "--witness", "1"]));
    reject(strong(f, &[], None));
}

#[test]
fn coverage_affine_indicator_matches_the_common_root_criterion() {
    // L=a*x+b, M=c*x+d. L*h+1-z=M*z=0, optionally z*h=0.
    // If M has a different root, there z=0 and z=1 both work even
    // with the anchor. If the roots agree, h at that root is the
    // only possible ambiguity, and the optional anchor resolves it.
    let mut programs = vec![];
    let mut expected = std::collections::BTreeMap::new();
    let field = |n: i32| {
        let v = F::from(u128::from(n.unsigned_abs()));
        if n < 0 { -v } else { v }
    };
    for mut code in 0..81 {
        let [a, b, c, d] = std::array::from_fn(|i| {
            let v = if i % 2 == 0 { [-2, 1, 3] } else { [-1, 0, 1] }[code % 3];
            code /= 3;
            v
        });
        let mut eq = Expression {
            q_c: F::one(),
            ..Default::default()
        };
        eq.push_multiplication_term(field(a), W(3), W(0));
        eq.push_addition_term(-F::one(), W(2));
        if b != 0 {
            eq.push_addition_term(field(b), W(3));
        }
        let mut guard = Expression::default();
        guard.push_multiplication_term(field(c), W(0), W(2));
        if d != 0 {
            guard.push_addition_term(field(d), W(2));
        }
        let mut ops = vec![Opcode::AssertZero(guard), Opcode::AssertZero(eq)];
        for anchor in [false, true] {
            if anchor {
                let mut e = Expression::default();
                e.push_multiplication_term(F::one(), W(2), W(3));
                ops.push(Opcode::AssertZero(e));
            }
            let id = programs.len();
            let mut item = artifact(vec![circuit(ops.clone(), &[2])]);
            item["name"] = json!(format!("test_{id}"));
            programs.push(item);
            if a * d == b * c {
                expected.insert(id, if anchor { json!([2, 3]) } else { json!([2]) });
            }
        }
    }
    assert_eq!(programs.len(), 162);
    with_input(json!({"name":"roots","functions":programs}), |f| {
        let report = success(scan(f, &["--coverage-proofs"]));
        let proofs = report["coverage_proofs"].as_array().unwrap();
        let actual: std::collections::BTreeMap<_, _> = proofs
            .iter()
            .map(|p| {
                (
                    p["statement"]["program"].as_u64().unwrap() as usize,
                    p["covered"].clone(),
                )
            })
            .collect();
        assert_eq!(proofs.len(), expected.len());
        assert_eq!(actual, expected);
    });
}

#[path = "equivalent.rs"]
mod equivalent;
#[path = "partition.rs"]
mod partition;
#[path = "pivot.rs"]
mod pivot;
#[path = "reference.rs"]
mod reference;

#[path = "source.rs"]
mod source;

#[path = "tower.rs"]
mod tower;

#[path = "intersection.rs"]
mod intersection;

#[path = "functional.rs"]
mod functional;

#[path = "branch.rs"]
mod branch;

#[test]
fn proof_summary_preserves_counts_and_exact_certificates() {
    with_input(artifact(vec![circuit(vec![add(0, 1)], &[1])]), |f| {
        let local = ["--local", "--from-scan", "--witness", "1"];
        for (flag, version) in [
            ("--local-proofs", 10),
            ("--strong-proofs", 11),
            ("--coverage-proofs", 12),
        ] {
            let mut args = vec![flag];
            if version != 10 {
                args.push("--local-proofs");
            }
            let full = success(scan(f, &args));
            args.push("--proof-summary");
            let mut brief = success(scan(f, &args));
            assert_eq!(brief["schema_version"], 13);
            assert_eq!(brief["proof_schema_version"], version);
            assert!(brief.get("summary_only").is_none());
            for field in [
                "summary",
                "fixed_mode",
                "target_mode",
                "local_proofs",
                "strong_proofs",
                "coverage_proofs",
            ] {
                assert_eq!(brief.get(field), full.get(field), "{field}");
            }
            let root = &brief["programs"][0]["circuits"][0];
            assert_eq!(
                root["variables"],
                full["programs"][0]["circuits"][0]["variables"]
            );
            assert!(root.get("targets").is_none());
            brief["summary"] = json!({"verified":0});
            brief["programs"] = json!([]);
            assert!(replay(f, &brief, &local));
            if version == 11 {
                success(strong(f, &["--from-scan"], Some(&brief)));
                reject(coverage(f, &["--from-scan"], Some(&brief)));
            }
            if version == 12 {
                success(coverage(f, &["--from-scan"], Some(&brief)));
                reject(strong(f, &["--from-scan"], Some(&brief)));
            }
            brief["fixed_mode"] = json!("public");
            assert!(!replay(f, &brief, &local));
        }
        reject(scan(f, &["--proof-summary"]));
    });
}

#[test]
fn proof_summary_cannot_promote_a_partial_proof() {
    with_input(artifact(vec![affine_test(3, false)]), |f| {
        let report = success(scan(f, &["--coverage-proofs", "--proof-summary"]));
        let check = |doc: &Value, w: &str| coverage(f, &["--from-scan", "--witness", w], Some(doc));
        success(check(&report, "4"));
        reject(check(&report, "3"));
        for (path, value) in [
            ("/proof_schema_version", json!(11)),
            ("/proof_schema_version", Value::Null),
            ("/schema_version", json!(9)),
            ("/schema_version", json!(12)),
            ("/target_mode", json!("returns")),
            ("/fixed_mode", json!("public")),
            ("/coverage_proofs/0/covered", json!([2, 3, 4])),
            (
                "/coverage_proofs/0/statement/artifact_sha256",
                json!("wrong"),
            ),
        ] {
            let mut forged = report.clone();
            *forged.pointer_mut(path).unwrap() = value;
            forged["summary"]["verified"] = json!(3);
            reject(check(&forged, "4"));
        }
    });
}

#[test]
fn large_mixed_rows_are_replayed_in_full() {
    // y = x_0 * (x_1 + ... + x_n). The very last product must not
    // disappear even when it is the only one with a free factor.
    let make = |n: u32, free: bool, copies: usize| {
        let mut e = Expression::default();
        for i in 1..=n {
            e.push_multiplication_term(F::one(), W(0), W(i));
        }
        e.push_addition_term(-F::one(), W(n + 1));
        let mut ops = vec![range(0, 8), add(0, n + 2)];
        ops.extend(vec![Opcode::AssertZero(e); copies]);
        let mut c = circuit(ops, &[n + 1]);
        c.private_parameters = (0..=n - u32::from(free)).map(W).collect();
        artifact(vec![c])
    };
    for n in [64, 127] {
        with_input(make(n, false, 1), |f| {
            reject(coverage(f, &[], None));
            let p = success(coverage(f, &["--large"], None));
            reject(coverage(f, &[], Some(&p)));
            let r = success(coverage(f, &["--large"], Some(&p)));
            assert_eq!(r["complete"], true);
            let s = success(strong(f, &["--large"], None));
            success(strong(f, &["--large"], Some(&s)));
        });
        with_input(make(n, true, 1), |f| {
            let p = success(coverage(f, &["--large"], None));
            let r = success(coverage(f, &["--large"], Some(&p)));
            assert_eq!(r["remaining"], json!([n, n + 1]));
            reject(strong(f, &["--large"], None));
        });
    }
    for (n, copies) in [(128, 1), (127, 65)] {
        with_input(make(n, false, copies), |f| {
            reject(coverage(f, &["--large"], None))
        });
    }
    with_input(make(127, false, 64), |f| {
        success(coverage(f, &["--large"], None));
    });
}
