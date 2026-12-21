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

// t^2 = u, u*t = x^3, y = (t-1)(u+t+1). Every cubic root gives y=x^3-1.
// Use only the shared input x and direct arithmetic rows.
fn cubic_relation(scale: bool, perturb: bool) -> Vec<Opcode<F>> {
    let one = F::one();
    let mut ops = vec![];
    let mut row = |mul: &[(i32, u32, u32)], lin: &[(i32, u32)], constant: i32| {
        let scalar = |v: i32| {
            if v < 0 {
                -F::from(v.unsigned_abs())
            } else {
                F::from(v as u32)
            }
        };
        let mut e = Expression {
            q_c: scalar(constant),
            ..Default::default()
        };
        for &(k, x, y) in mul {
            e.push_multiplication_term(scalar(k), W(x), W(y));
        }
        for &(k, x) in lin {
            e.push_addition_term(scalar(k), W(x));
        }
        ops.push(Opcode::AssertZero(e));
    };
    row(&[(1, 0, 0)], &[(-1, 4)], 0);
    row(&[(1, 1, 1)], &[(-1, 3)], 0);
    if scale {
        // x*t^3 = x^3 admits every t at x=0. Never divide by x.
        row(&[(1, 3, 1)], &[(-1, 5)], 0);
        row(&[(1, 5, 0), (-1, 4, 0)], &[], 0);
    } else {
        row(&[(7, 3, 1), (-7, 4, 0)], &[], 0);
    }
    row(&[], &[(1, 6), (-1, 1)], 1);
    row(&[], &[(1, 7), (-1, 3), (-1, 1)], -1);
    let mut out = Expression::default();
    out.push_multiplication_term(one, W(6), W(7));
    out.push_addition_term(-one, W(2));
    if perturb {
        out.push_addition_term(one, W(1));
    }
    ops.push(Opcode::AssertZero(out));
    ops
}

#[test]
fn monic_hidden_cubic_survives_row_order_and_rejects_symbolic_leading_terms() {
    for (scale, perturb) in [(false, false), (true, false), (false, true)] {
        let mut rows = cubic_relation(scale, perturb);
        for _ in 0..2 {
            with_input(artifact(vec![circuit(rows.clone(), &[2])]), |f| {
                let report = success(scan(f, &["--targets", "returns", "--local-proofs"]));
                let yes = !scale && !perturb;
                assert_eq!(report["summary"]["verified"], usize::from(yes), "{report}");
                if !yes {
                    reject(create(f));
                    return;
                }
                let proof = success(create(f));
                assert_eq!(proof["schema"], "dovod-local-bn254-v11");
                assert!(replay(f, &proof, LOCAL));
                assert!(replay(
                    f,
                    &report,
                    &["--local", "--from-scan", "--witness", "2"]
                ));
                let mut bad = proof.clone();
                bad["schema"] = json!("dovod-local-bn254-v10");
                assert!(!replay(f, &bad, LOCAL));
                let step = proof["steps"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .position(|s| s.get("monic_tower").is_some())
                    .unwrap();
                for (field, val) in [
                    ("root", json!(0)),
                    ("definitions", json!([])),
                    ("relation", json!(999)),
                    ("outputs", json!([0, 0])),
                ] {
                    let mut bad = proof.clone();
                    bad["steps"][step]["monic_tower"][0][field] = val;
                    assert!(!replay(f, &bad, LOCAL), "{bad}");
                }
            });
            rows.reverse();
        }
    }
}

#[test]
fn nested_monic_roots_transfer_only_the_output_to_a_caller() {
    // t^3=x, r^3=t, y=r^9. The relation for r has an earlier root as a
    // coefficient. At x=1 there are several admissible choices of r.
    let product = |a, b, z| {
        let mut e = Expression::default();
        e.push_multiplication_term(F::one(), W(a), W(b));
        e.push_addition_term(-F::one(), W(z));
        Opcode::AssertZero(e)
    };
    let mut child = circuit(
        vec![
            product(1, 1, 3),
            product(3, 1, 0),
            product(4, 4, 5),
            product(5, 4, 1),
            product(5, 5, 6),
            product(6, 6, 7),
            product(7, 4, 2),
        ],
        &[2],
    );
    with_input(artifact(vec![child.clone()]), |file| {
        let p = success(create(file));
        assert_eq!(p["steps"][0]["monic_tower"].as_array().unwrap().len(), 2);
        let mut reordered = p.clone();
        reordered["steps"][0]["monic_tower"]
            .as_array_mut()
            .unwrap()
            .reverse();
        assert!(!replay(file, &reordered, LOCAL));
        let cov = success(coverage(file, &[], None));
        assert_eq!(cov["statement"]["schema"], "dovod-coverage-bn254-v6");
        assert_eq!(
            success(coverage(file, &[], Some(&cov)))["covered"],
            json!([2])
        );
        reject(strong(file, &[], None));
        let parent = circuit(vec![call(1, 0, &[1])], &[1]);
        with_input(artifact(vec![parent, child.clone()]), |f| {
            let mut proof = success(strong(f, &[], None));
            assert_eq!(proof["statement"]["schema"], "dovod-strong-bn254-v7");
            success(strong(f, &[], Some(&proof)));
            proof["statement"]["schema"] = json!("dovod-strong-bn254-v6");
            reject(strong(f, &[], Some(&proof)));
        });
        let Opcode::AssertZero(e) = &mut child.opcodes[3] else {
            unreachable!()
        };
        e.q_c += F::one();
        with_input(artifact(vec![child]), |f| {
            let mut bad = p.clone();
            bad["artifact_sha256"] = json!(format!(
                "{:064x}",
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(f).unwrap()))
            ));
            assert!(!replay(f, &bad, LOCAL));
            reject(create(f));
        });
    });
}

#[test]
fn monic_pair_checks_every_permutation_of_five_assertions() {
    // x,y,a,b,s,t are w0,w1,w3,w4,w5,w6. Only a+b and ab are fixed.
    let one = F::one();
    let row = |mul: &[(F, u32, u32)], lin: &[(F, u32)]| {
        let mut e = Expression::default();
        for &(k, x, y) in mul {
            e.push_multiplication_term(k, W(x), W(y));
        }
        for &(k, x) in lin {
            e.push_addition_term(k, W(x));
        }
        Opcode::AssertZero(e)
    };
    let rows = [
        row(&[], &[(one, 3), (one, 4), (-one, 0), (-one, 1)]),
        row(&[(one, 3, 4), (-one, 0, 1)], &[]),
        row(&[(one, 3, 3)], &[(-one, 5)]),
        row(&[(one, 4, 4)], &[(-one, 6)]),
        row(&[(one, 5, 3), (one, 6, 4)], &[(-one, 2)]),
    ];
    for mut rank in 0..120 {
        let mut ops = rows.to_vec();
        for k in (2..=5).rev() {
            ops.swap(k - 1, rank % k);
            rank /= k;
        }
        let mut c = circuit(ops, &[2]);
        c.private_parameters.insert(W(1));
        with_input(artifact(vec![c]), |file| {
            let r = success(scan(
                file,
                &[
                    "--fixed",
                    "all-params",
                    "--targets",
                    "all",
                    "--no-refine",
                    "--local-proofs",
                ],
            ));
            assert_eq!(r["summary"]["verified"], 1);
            assert_eq!(r["summary"]["unknown"], 4);
            assert_eq!(
                r["programs"][0]["circuits"][0]["targets"]
                    .as_array()
                    .unwrap()
                    .iter()
                    .find(|t| t["witness_index"] == 2)
                    .unwrap()["decided_by"],
                "linear_propagation"
            );
            assert!(replay(
                file,
                &r,
                &["--local", "--from-scan", "--witness", "2"]
            ));
        });
    }
}

#[test]
fn wide_monic_output_respects_the_row_limit_and_replay_scope() {
    // u=t², u*t=x. Repeated terms model a flattened sum without
    // introducing a separate accumulation wire per term.
    for width in [65, 257, 512, 513] {
        let mut square = Expression::default();
        square.push_multiplication_term(F::one(), W(1), W(1));
        square.push_addition_term(-F::one(), W(3));
        let mut cube = Expression::default();
        cube.push_multiplication_term(F::one(), W(3), W(1));
        cube.push_addition_term(-F::one(), W(0));
        let mut sum = Expression::default();
        for _ in 1..width {
            sum.push_multiplication_term(F::one(), W(3), W(1));
        }
        sum.push_addition_term(-F::one(), W(2));
        let rows = [square, cube, sum]
            .into_iter()
            .map(Opcode::AssertZero)
            .collect();
        with_input(artifact(vec![circuit(rows, &[2])]), |f| {
            let r = success(scan(f, &["--targets", "returns", "--no-refine"]));
            assert_eq!(r["summary"]["verified"], usize::from(width <= 512));
            if width > 512 {
                reject(create(f));
                return;
            }
            let mut proof = success(create(f));
            assert!(replay(f, &proof, LOCAL));
            assert_eq!(proof["schema"], "dovod-local-bn254-v11");
            proof["steps"].as_array_mut().unwrap().push(json!([2]));
            assert!(!replay(f, &proof, LOCAL));
        });
    }
}
