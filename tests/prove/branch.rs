use super::*;

// x = d*q+r, z = r + c*gate(b), y = mask(b)*q.
// Exactly b and x are shared. 0<=q,r,z<=3. Switch both polarities
// independently to test whether a bound leaks out of its branch.
fn example(d: u32, c: i32, gate: bool, mask: bool) -> Circuit<F> {
    let factor = |positive| {
        if positive {
            (F::zero(), F::one())
        } else {
            (F::one(), -F::one())
        }
    };
    let k = F::from(c.unsigned_abs()) * if c < 0 { -F::one() } else { F::one() };
    let (a, t) = factor(gate);
    let mut division = Expression::default();
    division.push_addition_term(-F::one(), W(1));
    division.push_addition_term(F::from(d), W(2));
    division.push_addition_term(F::one(), W(3));
    let mut shift = Expression {
        q_c: a * k,
        ..Default::default()
    };
    shift.push_addition_term(t * k, W(0));
    shift.push_addition_term(F::one(), W(3));
    shift.push_addition_term(-F::one(), W(4));
    let (a, t) = factor(mask);
    let mut out = Expression::default();
    out.push_multiplication_term(t, W(0), W(2));
    out.push_addition_term(a, W(2));
    out.push_addition_term(-F::one(), W(5));
    let mut f = circuit(
        vec![
            range(0, 1),
            range(2, 2),
            range(3, 2),
            range(4, 2),
            Opcode::AssertZero(division),
            Opcode::AssertZero(shift),
            Opcode::AssertZero(out),
        ],
        &[5],
    );
    f.private_parameters.insert(W(1));
    f
}

// Integer enumeration, independent of the translator, search and verifier.
// Every solution is reached: b,q,r are bounded, x,z,y are their functions.
// All results fit in [-3,18]; a negative z fails RANGE(2) also in BN254.
fn oracle(d: u32, c: i32, gate: bool, mask: bool) -> [bool; 4] {
    let mut groups = std::collections::BTreeMap::new();
    let mut unique = [true; 4];
    for b in [false, true] {
        for q in 0..4 {
            for r in 0..4 {
                let x = d as i32 * q + r;
                let z = r + if b == gate { c } else { 0 };
                if !(0..4).contains(&z) {
                    continue;
                }
                let row = [q, r, z, if b == mask { q } else { 0 }];
                let first = groups.entry((x, b)).or_insert(row);
                for i in 0..4 {
                    unique[i] &= first[i] == row[i];
                }
            }
        }
    }
    unique
}

#[test]
fn branch_static_and_coverage_never_contradict_exhaustive_enumeration() {
    let mut circuits = vec![];
    let mut expected = vec![];
    for d in 1..=5 {
        for c in -3..=3 {
            for gate in [false, true] {
                for mask in [false, true] {
                    circuits.push(example(d, c, gate, mask));
                    expected.push(oracle(d, c, gate, mask));
                }
            }
        }
    }
    assert!(expected.iter().any(|e| !e[3]));
    assert!(expected.iter().any(|e| e[3] && !e[0]));
    with_input(artifact(circuits), |f| {
        let report = success(scan(f, &["--no-refine", "--coverage-proofs"]));
        let rows = report["programs"][0]["circuits"].as_array().unwrap();
        assert_eq!(rows.len(), expected.len());
        let mut branch_proofs = 0;
        for row in rows {
            let i = row["index"].as_u64().unwrap() as usize;
            let targets = row["targets"].as_array().unwrap();
            assert_eq!(targets.len(), 4);
            for t in targets {
                let w = t["witness_index"].as_u64().unwrap() as usize;
                if !expected[i][w - 2] {
                    assert_eq!(t["status"], "unknown", "case {i} w{w}");
                }
            }
        }
        for proof in report["coverage_proofs"].as_array().unwrap() {
            let i = proof["statement"]["circuit"].as_u64().unwrap() as usize;
            let receipt = success(coverage(f, &["--circuit", &i.to_string()], Some(proof)));
            for w in receipt["covered"].as_array().unwrap() {
                assert!(
                    expected[i][w.as_u64().unwrap() as usize - 2],
                    "case {i} {w}"
                );
            }
            if proof["steps"]
                .as_array()
                .unwrap()
                .iter()
                .any(|s| s.get("branch").is_some())
            {
                branch_proofs += 1;
            }
        }
        assert!(branch_proofs > 0);
    });
}

#[test]
fn branch_replay_rejects_weakened_range_missing_selector_and_version_downgrade() {
    let f = example(3, 1, false, false);
    with_input(artifact(vec![f.clone()]), |file| {
        let p = success(coverage(file, &[], None));
        assert_eq!(p["statement"]["schema"], "dovod-coverage-bn254-v9");
        assert_eq!(p["covered"], json!([5]));
        assert_eq!(p["steps"], json!([{"branch":0}]));
        success(coverage(file, &["--witness", "5"], Some(&p)));
        reject(strong(file, &[], None));
        let local = success(prove(file, &["--format", "json"]));
        let proof = &local["outputs"][0]["proof"];
        let args = ["--local", "--witness", "5"];
        assert_eq!(proof["schema"], "dovod-local-bn254-v13");
        assert!(replay(file, proof, &args));
        for w in [1, 2, 5, 999] {
            let mut bad = p.clone();
            bad["steps"] = json!([{"branch":w}]);
            reject(coverage(file, &[], Some(&bad)));
        }
        let mut bad = p.clone();
        bad["statement"]["schema"] = json!("dovod-coverage-bn254-v8");
        reject(coverage(file, &[], Some(&bad)));
        for (site, op) in [(0, range(0, 2)), (3, range(4, 3))] {
            let mut altered = f.clone();
            altered.opcodes[site] = op;
            with_input(artifact(vec![altered]), |other| {
                let mut changed = p.clone();
                let digest = num_bigint::BigUint::from_bytes_be(&Sha256::digest(
                    std::fs::read(other).unwrap(),
                ));
                changed["statement"]["artifact_sha256"] = json!(format!("{digest:064x}"));
                reject(coverage(other, &[], Some(&changed)));
            });
        }
    });
}

#[test]
fn branch_strong_requires_both_bounds_and_replays_in_dependencies() {
    // Whichever bit is selected, one of two shifted bounds forces r<=2.
    let mut child = example(3, 1, false, false);
    child.opcodes.push(range(6, 2));
    let mut shift = Expression::default();
    shift.push_addition_term(F::one(), W(0));
    shift.push_addition_term(F::one(), W(3));
    shift.push_addition_term(-F::one(), W(6));
    child.opcodes.push(Opcode::AssertZero(shift));
    let mut parent = circuit(vec![call(1, 0, &[2])], &[2]);
    parent.private_parameters.insert(W(1));
    let Opcode::Call { inputs, .. } = &mut parent.opcodes[0] else {
        unreachable!()
    };
    inputs.push(W(1));
    with_input(artifact(vec![parent, child]), |f| {
        let p = checked(f, &["--circuit", "1"]);
        assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v10");
        let p = checked(f, &[]);
        assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v10");
        assert_eq!(p["dependencies"][0][1][0], json!({"branch":0}));
        let mut old = p.clone();
        old["statement"]["schema"] = json!("dovod-strong-bn254-v9");
        reject(strong(f, &[], Some(&old)));
        let mut missing = p;
        missing["dependencies"] = json!([]);
        reject(strong(f, &[], Some(&missing)));
    });
}

#[test]
fn branch_weaker_constraint_still_reports_a_certified_pair() {
    // For x=3 the same inputs allow (q,r)=(1,0) and (0,3) when only
    // the original two-bit bound applies to r. Exercise both orders: with the zero branch
    // empty an erroneous union can still stop before visiting the one.
    for (shift, mask) in [(0, false), (1, true)] {
        with_input(artifact(vec![example(3, shift, false, mask)]), |f| {
            let report = success(
                Command::new(super::super::super::BIN)
                    .args([
                        "scan",
                        f,
                        "--no-refine",
                        "--targets",
                        "returns",
                        "--format",
                        "json",
                        "--timeout",
                        "15000",
                    ])
                    .output()
                    .unwrap(),
            );
            let target = &report["programs"][0]["circuits"][0]["targets"][0];
            assert_eq!(target["witness_index"], 5);
            assert_eq!(target["status"], "unsafe", "mask={mask} {target}");
            assert_eq!(target["certificate"]["checked_opcodes"], 7);
            assert_eq!(target["certificate"]["status"], "certified", "{target}");
        });
    }
}
