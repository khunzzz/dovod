use super::*;

fn field(n: i32) -> F {
    let v = F::from(n.unsigned_abs());
    if n < 0 { -v } else { v }
}

// (a*x + b*y - c)*h = 0. For every input h=0 is a solution. Exactly
// when the coefficient has a root can h also take a different value.
fn linear_factor(a: F, b: F, c: F, bits: u32) -> Circuit<F> {
    let mut row = Expression::default();
    row.push_multiplication_term(a, W(0), W(2));
    row.push_multiplication_term(b, W(2), W(1));
    if !c.is_zero() {
        row.push_addition_term(-c, W(2));
    }
    let mut f = circuit(
        vec![range(0, bits), range(1, bits), Opcode::AssertZero(row)],
        &[2],
    );
    f.private_parameters.insert(W(1));
    f
}

#[test]
fn pivot_matches_enumeration_of_signed_two_digit_sums() {
    let mut programs = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for a in [-2, -1, 1, 2] {
        for d in [-4, -3, -2, -1, 1, 2, 3, 4] {
            let b = a * d;
            for c in -31..=31 {
                let unique = !(0..=3).any(|x| (0..=3).any(|y| a * x + b * y == c));
                let i = programs.len();
                let mut v = artifact(vec![linear_factor(field(a), field(b), field(c), 2)]);
                v["name"] = json!(format!("pivot_{i}"));
                programs.push(v);
                if unique {
                    expected.insert(i);
                }
            }
        }
    }
    assert_eq!(programs.len(), 2016);
    with_input(json!({"name":"pivots","functions":programs}), |f| {
        let report = success(scan(f, &["--strong-proofs"]));
        let proofs = report["strong_proofs"].as_array().unwrap();
        let actual: std::collections::BTreeSet<_> = proofs
            .iter()
            .map(|p| {
                assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v3");
                assert_eq!(p["steps"], json!([{"pivot":2}]));
                p["statement"]["program"].as_u64().unwrap() as usize
            })
            .collect();
        assert_eq!(proofs.len(), expected.len());
        assert_eq!(actual, expected);
    });
}

fn rebind(p: &Value, f: &str) -> Value {
    let mut q = p.clone();
    let digest = num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(f).unwrap()));
    q["statement"]["artifact_sha256"] = json!(format!("{digest:064x}"));
    q
}

#[test]
fn pivot_uses_nonzero_product_even_with_many_indicator_consumers() {
    // (x-t)*h+z=1, (x-t)*z=0, z*v_i=0, x*u=c. At x=t the
    // output h is free. Only t=0 and c != 0 exclude that case.
    let make = |t, c, uses| {
        let factor = |w| {
            let mut r = Expression::default();
            r.push_multiplication_term(F::one(), W(0), W(w));
            if t != 0 {
                r.push_addition_term(-field(t), W(w));
            }
            r
        };
        let product = |a, b, k| {
            let mut r = Expression {
                q_c: -field(k),
                ..Default::default()
            };
            r.push_multiplication_term(F::one(), W(a), W(b));
            Opcode::AssertZero(r)
        };
        let mut h = factor(1);
        h.push_addition_term(F::one(), W(2));
        h.q_c = -F::one();
        let mut ops = vec![Opcode::AssertZero(h), Opcode::AssertZero(factor(2))];
        ops.extend((0..uses).map(|i| product(2, 4 + i, 0)));
        ops.push(product(0, 3, c));
        artifact(vec![circuit(ops, &[1])])
    };
    for count in [0, 300] {
        with_input(make(0, 1, count), |f| {
            let proof = success(coverage(f, &[], None));
            assert_eq!(proof["covered"], json!([1, 2, 3]));
            assert!(
                proof["steps"]
                    .as_array()
                    .unwrap()
                    .contains(&json!({"pivot":0}))
            );
            success(coverage(f, &[], Some(&proof)));
            for (shift, rhs) in [(0, 0), (1, 1)] {
                with_input(make(shift, rhs, count), |bad| {
                    let actual = success(coverage(bad, &[], None));
                    assert!(!actual["covered"].as_array().unwrap().contains(&json!(1)));
                    reject(coverage(bad, &[], Some(&rebind(&proof, bad))));
                });
            }
        });
    }
}

#[test]
fn pivot_checks_all_modular_lifts_and_binds_the_step_version() {
    // g=(p-1)/2. A zero at x+y=23 requires looking past eleven multiples
    // of p. With two 5-bit inputs the first unreachable sum is 63.
    let g = -field(2).inverse();
    let case = |v| artifact(vec![linear_factor(g, g, g * field(v), 5)]);
    with_input(case(63), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["steps"], json!([{"pivot":2}]));
        let mut bad = p.clone();
        bad["statement"]["schema"] = json!("dovod-strong-bn254-v2");
        reject(strong(f, &[], Some(&bad)));
        for v in [0, 1, 2, 23, 62] {
            with_input(case(v), |other| {
                reject(strong(other, &[], None));
                reject(strong(other, &[], Some(&rebind(&p, other))));
            });
        }
        let mut unbounded = linear_factor(g, g, g * field(63), 5);
        unbounded.opcodes[1] = range(1, 6);
        with_input(artifact(vec![unbounded]), |other| {
            reject(strong(other, &[], Some(&rebind(&p, other))));
        });
    });
}

fn guarded_sum(offset: i32, bits: u32) -> Circuit<F> {
    // z=1 iff x=10. At z=1, t=x+offset must fit the declared range.
    let mut e = Expression {
        q_c: F::one(),
        ..Default::default()
    };
    e.push_multiplication_term(-F::one(), W(0), W(1));
    e.push_addition_term(field(10), W(1));
    e.push_addition_term(-F::one(), W(2));
    let mut guard = Expression::default();
    guard.push_multiplication_term(F::one(), W(0), W(2));
    guard.push_addition_term(field(-10), W(2));
    let mut t = Expression::default();
    t.push_multiplication_term(F::one(), W(2), W(0));
    t.push_addition_term(field(offset), W(2));
    t.push_addition_term(-F::one(), W(3));
    circuit(
        vec![
            range(0, 8),
            Opcode::AssertZero(e),
            Opcode::AssertZero(guard),
            Opcode::AssertZero(t),
            range(3, bits),
        ],
        &[2],
    )
}

#[test]
fn pivot_replays_the_zero_branch_and_rejects_a_one_unit_change() {
    with_input(artifact(vec![guarded_sum(246, 8)]), |f| {
        let strong_p = checked(f, &[]);
        assert_eq!(strong_p["statement"]["schema"], "dovod-strong-bn254-v3");
        let p = success(coverage(f, &[], None));
        assert_eq!(p["statement"]["schema"], "dovod-coverage-bn254-v2");
        assert_eq!(p["covered"], json!([1, 2, 3]));
        assert!(p["steps"].as_array().unwrap().contains(&json!({"pivot":1})));
        let r = success(scan(f, &["--coverage-proofs"]));
        assert_eq!(r["coverage_proofs"], json!([p]));
        success(coverage(f, &["--from-scan", "--witness", "1"], Some(&r)));
        let mut forged = p.clone();
        forged["statement"]["schema"] = json!("dovod-coverage-bn254-v1");
        reject(coverage(f, &[], Some(&forged)));
        for steps in [
            json!([{"pivot":1}]),
            json!([{"indicator":1},{"pivot":1},{"pivot":1}]),
            json!([{"indicator":1},{"pivot":1000}]),
        ] {
            forged = p.clone();
            forged["steps"] = steps;
            reject(coverage(f, &[], Some(&forged)));
        }
        for (off, bits) in [(245, 8), (246, 9), (-10, 8)] {
            with_input(artifact(vec![guarded_sum(off, bits)]), |other| {
                reject(strong(other, &[], Some(&rebind(&strong_p, other))));
                reject(coverage(other, &[], Some(&rebind(&p, other))));
                let weak = success(coverage(other, &[], None));
                assert_eq!(weak["covered"], json!([2, 3]));
                assert_eq!(weak["statement"]["schema"], "dovod-coverage-bn254-v1");
                success(coverage(other, &[], Some(&weak)));
            });
        }
    });
}

#[test]
fn pivot_strong_omission_keeps_every_output_in_the_goal() {
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};
    let op = Opcode::BlackBoxFuncCall(BlackBoxFuncCall::Blake3 {
        inputs: vec![FunctionInput::Witness(W(0))],
        outputs: Box::new(std::array::from_fn(|i| W(1 + i as u32))),
    });
    let mut ops = vec![op];
    ops.extend((1..=32).map(|i| add(0, i)));
    with_input(artifact(vec![circuit(ops.clone(), &[1])]), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v3");
        let receipt = success(strong(f, &[], Some(&p)));
        assert_eq!(receipt["targets"], 32);
        assert_eq!(receipt["omitted_black_boxes"], json!([0]));
        let mut downgraded = p.clone();
        downgraded["statement"]["schema"] = json!("dovod-strong-bn254-v1");
        reject(strong(f, &[], Some(&downgraded)));
        ops.pop();
        with_input(artifact(vec![circuit(ops, &[1])]), |other| {
            let mut short = rebind(&p, other);
            short["steps"].as_array_mut().unwrap().pop();
            reject(strong(other, &[], Some(&short)));
            // A new proof must explicitly use the functional contract.
            let upgraded = checked(other, &[]);
            assert_eq!(upgraded["statement"]["schema"], "dovod-strong-bn254-v9");
            assert_eq!(
                upgraded["steps"].as_array().unwrap().last(),
                Some(&json!({"functional":0}))
            );
        });
    });
}

#[test]
fn pivot_requires_every_other_factor_to_be_known_and_rejects_squares() {
    // Even a nonzero constant on the right does not fix a pair of free
    // factors or a square root. No assumptions come from the witness id.
    for y in [1, 2] {
        let mut r = Expression {
            q_c: -F::one(),
            ..Default::default()
        };
        r.push_multiplication_term(F::one(), W(1), W(y));
        with_input(
            artifact(vec![circuit(vec![Opcode::AssertZero(r)], &[1])]),
            |f| {
                reject(strong(f, &[], None));
                let bad = json!({"statement":{
                "schema":"dovod-strong-bn254-v3","program":0,"circuit":0,
                "fixed":"all-params","outputs":1,"intermediates":y-1,
            },"steps":[{"pivot":0}]});
                reject(strong(f, &[], Some(&rebind(&bad, f))));
            },
        );
    }
}

fn single_inverse() -> Circuit<F> {
    let mut row = Expression {
        q_c: -F::one(),
        ..Default::default()
    };
    row.push_multiplication_term(F::one(), W(0), W(1));
    row.push_addition_term(F::one(), W(1));
    circuit(vec![Opcode::AssertZero(row)], &[1])
}

#[test]
fn pivot_local_keeps_old_prefixes_and_binds_the_input_policy() {
    // w1 = 1/(w0+1), w2 = w0+1. Both are unique for fixed w0,
    // but knowing only public inputs does not fix a private w0.
    let mut c = single_inverse();
    c.opcodes.push(add(0, 2));
    c.return_values = PublicInputs([W(1), W(2)].into());
    with_input(artifact(vec![c]), |f| {
        let p = success(prove(f, &["--format", "json"]));
        let out = &p["outputs"][0];
        assert_eq!(out["method"], "local");
        let proof = &out["proof"];
        assert_eq!(proof["schema"], "dovod-local-bn254-v7");
        assert_eq!(proof["steps"], json!([[1],{"pivot":0}]));
        assert_eq!(p["outputs"][1]["proof"]["schema"], "dovod-local-bn254-v1");
        let opts = ["--local", "--witness", "1"];
        assert!(replay(f, proof, &opts));
        let mut old = proof.clone();
        old["schema"] = json!("dovod-local-bn254-v6");
        assert!(!replay(f, &old, &opts));
        let mut public = proof.clone();
        public["fixed"] = json!("public");
        assert!(!replay(
            f,
            &public,
            &["--local", "--witness", "1", "--fixed", "public"]
        ));
        let scan_public = success(scan(f, &["--local-proofs", "--fixed", "public"]));
        assert_eq!(scan_public["local_proofs"]["outputs"], json!([]));
        let shared = success(prove(f, &["--shared"]));
        for w in ["1", "2"] {
            assert!(replay(
                f,
                &shared,
                &["--local", "--from-prove", "--witness", w]
            ));
        }
    });
}

#[test]
fn pivot_local_imports_use_their_own_branch_and_promote_parent_versions() {
    let root = circuit(vec![call(1, 0, &[1])], &[1]);
    with_input(artifact(vec![root, single_inverse()]), |f| {
        let full = checked(f, &[]);
        assert_eq!(full["statement"]["schema"], "dovod-strong-bn254-v3");
        assert_eq!(full["dependencies"], json!([[1,[{"pivot":0}]]]));
        let p = success(coverage(f, &[], None));
        assert_eq!(p["statement"]["schema"], "dovod-coverage-bn254-v2");
        success(coverage(f, &[], Some(&p)));
        let mut mismatched = p.clone();
        mismatched["statement"]["schema"] = json!("dovod-coverage-bn254-v1");
        reject(coverage(f, &[], Some(&mismatched)));
        let r = success(scan(f, &["--coverage-proofs", "--local-proofs"]));
        for id in ["0", "1"] {
            let item = &r["local_proofs"]["outputs"][id.parse::<usize>().unwrap()];
            assert_eq!(item["local_ref"]["schema"], "dovod-local-bn254-v7");
            assert!(replay(
                f,
                &r,
                &["--local", "--witness", "1", "--circuit", id, "--from-scan"]
            ));
            success(coverage(f, &["--from-scan", "--circuit", id], Some(&r)));
        }
    });
}

#[test]
fn gap_matches_all_two_bit_sums_with_non_nested_weights() {
    // All x,y in 0..=3. The second coefficient need not be a multiple
    // of the first, so gcd and the total width alone are insufficient.
    let mut programs = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for a in [-6, -3, 2, 5] {
        for b in [-7, -4, 3, 8] {
            for c in -43..=43 {
                let i = programs.len();
                if !(0..=3).any(|x| (0..=3).any(|y| a * x + b * y == c)) {
                    expected.insert(i);
                }
                let mut v = artifact(vec![linear_factor(field(a), field(b), field(c), 2)]);
                v["name"] = json!(format!("gap_{i}"));
                programs.push(v);
            }
        }
    }
    with_input(json!({"name":"gaps","functions":programs}), |f| {
        let r = success(scan(f, &["--strong-proofs"]));
        let proofs = r["strong_proofs"].as_array().unwrap();
        let actual: std::collections::BTreeSet<_> = proofs
            .iter()
            .map(|p| p["statement"]["program"].as_u64().unwrap() as usize)
            .collect();
        assert_eq!(actual, expected);
        assert!(proofs.iter().any(|p| p["steps"] == json!([{"gap":2}])));
    });
}

#[test]
fn gap_requires_a_unique_integer_lift() {
    // x + (p-1)/2*y = p-1. x=0,y=2 is possible. Shift the target
    // to 1: x=1,y=2 with coefficient 2 reaches p+1. Both lifts must be considered.
    let g = -field(2).inverse();
    let test = |a, b, t| artifact(vec![linear_factor(a, b, t, 2)]);
    with_input(test(field(2), field(3), field(1)), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["steps"], json!([{"gap":2}]));
        let mut old = p.clone();
        old["statement"]["schema"] = json!("dovod-strong-bn254-v3");
        old["steps"] = json!([{"pivot":2}]);
        reject(strong(f, &[], Some(&old)));
        for (a, b, t) in [
            (field(2), field(3), field(2)),
            (field(1), g, -F::one()),
            (field(2), g, field(1)),
            // gcd(5,g)=1. Only the lift p+4 works, at x=1,y=2.
            (field(5), g, field(4)),
        ] {
            with_input(test(a, b, t), |other| {
                reject(strong(other, &[], None));
                reject(strong(other, &[], Some(&rebind(&p, other))));
            });
        }
    });
}

fn canonical_bits() -> Circuit<F> {
    let mut ops = (1..=254).map(|w| range(w, 1)).collect::<Vec<_>>();
    let mut pack = Expression::default();
    let mut weight = F::one();
    for i in 1..=254 {
        pack.push_addition_term(weight, W(i));
        weight = weight + weight;
    }
    pack.push_addition_term(-F::one(), W(0));
    ops.push(Opcode::AssertZero(pack));
    // Guard against the first larger bit of p-1. Prefix equality is the
    // product of prior required one bits, since zero bits are guarded.
    let cap = num_bigint::BigUint::from_bytes_be(&(-F::one()).to_be_bytes());
    let mut eq = W(254);
    let mut next = 255;
    for i in (0..253).rev() {
        let mut e = Expression::default();
        e.push_multiplication_term(F::one(), eq, W(1 + i));
        if cap.bit(i.into()) {
            eq = W(next);
            next += 1;
            e.push_addition_term(-F::one(), eq);
        }
        ops.push(Opcode::AssertZero(e));
    }
    circuit(ops, &[1])
}

#[test]
fn canonical_checks_the_last_bit_and_every_digit_bound() {
    let c = canonical_bits();
    with_input(artifact(vec![c.clone()]), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v4");
        assert_eq!(p["steps"][0], json!({"canonical":254}));
        let cov = success(coverage(f, &[], None));
        assert_eq!(cov["statement"]["schema"], "dovod-coverage-bn254-v3");
        success(coverage(f, &[], Some(&cov)));
        let mut downgraded = p.clone();
        downgraded["statement"]["schema"] = json!("dovod-strong-bn254-v3");
        reject(strong(f, &[], Some(&downgraded)));
        let mut missing = c.clone();
        // Now the bit strings for 0 and p are both permitted at input 0.
        missing.opcodes.pop();
        let mut wide = c.clone();
        wide.opcodes[1] = range(2, 2);
        let mut changed = c.clone();
        if let Opcode::AssertZero(e) = &mut changed.opcodes[254] {
            e.linear_combinations[2].0 = F::one();
        }
        for bad in [missing, wide, changed] {
            with_input(artifact(vec![bad]), |other| {
                reject(strong(other, &[], Some(&rebind(&p, other))));
                reject(strong(other, &[], None));
                reject(coverage(other, &[], Some(&rebind(&cov, other))));
            });
        }
    })
}

fn split_digits() -> Circuit<F> {
    let mut low = Expression::default();
    low.push_addition_term(field(1), W(1));
    low.push_addition_term(field(4), W(2));
    low.push_addition_term(-F::one(), W(4));
    let mut high = Expression::default();
    high.push_addition_term(field(16), W(3));
    high.push_addition_term(F::one(), W(4));
    high.push_addition_term(-F::one(), W(0));
    circuit(
        vec![
            range(1, 2),
            range(2, 2),
            range(3, 2),
            Opcode::AssertZero(low),
            Opcode::AssertZero(high),
        ],
        &[1],
    )
}

#[test]
fn digits_survive_a_full_basis_without_dropping_free_columns() {
    // More unrelated pivots than the budget allows. None constrain w1..w4.
    let prefix: Vec<_> = (0..8193)
        .map(|i| {
            let mut row = Expression::default();
            for w in 10 + 3 * i..13 + 3 * i {
                row.push_addition_term(F::one(), W(w));
            }
            Opcode::AssertZero(row)
        })
        .collect();
    let mut pack = Expression::default();
    for (w, k) in [(0, -1), (1, 1), (2, 2), (3, 4)] {
        pack.push_addition_term(field(k), W(w));
    }
    let mut ops = vec![
        range(1, 1),
        range(2, 1),
        range(3, 1),
        Opcode::AssertZero(pack),
    ];
    let mut last = Value::Null;
    for (ops, expected) in [
        ([ops.clone(), prefix.clone()].concat(), 3),
        ([prefix.clone(), ops.clone()].concat(), prefix.len() + 3),
    ] {
        with_input(artifact(vec![circuit(ops, &[1])]), |f| {
            let p = success(coverage(f, &[], None));
            assert_eq!(p["covered"], json!([1, 2, 3]));
            assert_eq!(p["steps"], json!([{"digits":[[expected, "1"]]}]));
            success(coverage(f, &[], Some(&p)));
            let r = success(scan(f, &["--targets", "returns", "--no-refine"]));
            assert_eq!(r["summary"]["verified"], 1);
            last = p;
        });
    }
    // w4 can absorb any change in w1. A full table must never cause a
    // missing pivot column to vanish from the proof obligation.
    let Opcode::AssertZero(e) = &mut ops[3] else {
        unreachable!()
    };
    e.push_addition_term(F::one(), W(4));
    with_input(artifact(vec![circuit([prefix, ops].concat(), &[1])]), |f| {
        reject(coverage(f, &[], None));
        reject(coverage(f, &[], Some(&rebind(&last, f))));
        let r = success(scan(f, &["--targets", "returns", "--no-refine"]));
        assert_eq!(r["summary"]["unknown"], 1);
    });
}

#[test]
fn digits_reconstruct_the_combination_and_check_the_sweep() {
    with_input(artifact(vec![split_digits()]), |f| {
        let p = checked(f, &[]);
        assert_eq!(
            p["steps"],
            json!([{"digits":[[3,"1"],[4,"1"]]},{"forward":1}])
        );
        for forged in [
            json!({"digits":[[3,"1"]]}),
            json!({"digits":[[3,"1"],[4,"2"]]}),
            json!({"digits":[[3,"1"],[3,"1"]]}),
            json!({"digits":[[4,"1"],[3,"1"]]}),
        ] {
            let mut bad = p.clone();
            bad["steps"][0] = forged;
            reject(strong(f, &[], Some(&bad)));
        }
        let mut bad = p.clone();
        bad["steps"][1]["forward"] = json!(2);
        reject(strong(f, &[], Some(&bad)));
        let mut wide = split_digits();
        wide.opcodes[0] = range(1, 3);
        // Input 4 now permits digits (4,0,0) and (0,1,0).
        with_input(artifact(vec![wide]), |other| {
            reject(strong(other, &[], None));
            reject(strong(other, &[], Some(&rebind(&p, other))));
        });
        let r = success(scan(f, &["--fixed", "public", "--local-proofs"]));
        assert_eq!(r["local_proofs"]["outputs"], json!([]));
    });
}

#[test]
fn digits_promote_dependencies_and_replay_from_both_reports() {
    with_input(
        artifact(vec![circuit(vec![call(1, 0, &[1])], &[1]), split_digits()]),
        |f| {
            let p = checked(f, &[]);
            assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v4");
            let s = success(scan(f, &["--coverage-proofs", "--local-proofs"]));
            let shared = success(prove(f, &["--shared"]));
            for id in ["0", "1"] {
                let receipt = success(coverage(f, &["--from-scan", "--circuit", id], Some(&s)));
                assert_eq!(receipt["statement"]["schema"], "dovod-coverage-bn254-v3");
                let item = &s["local_proofs"]["outputs"][id.parse::<usize>().unwrap()];
                assert_eq!(item["local_ref"]["schema"], "dovod-local-bn254-v8");
                assert!(replay(
                    f,
                    &s,
                    &["--local", "--witness", "1", "--circuit", id, "--from-scan"]
                ));
            }
            assert!(replay(
                f,
                &shared,
                &["--local", "--witness", "1", "--from-prove"]
            ));
        },
    )
}

#[test]
fn canonical_static_respects_private_inputs_and_ablation() {
    let file = "examples/certificates/canonical_bits.json";
    let regular = success(scan(file, &[]));
    assert_eq!(regular["summary"]["targets"], 1257);
    assert_eq!(regular["summary"]["verified"], 1257);
    assert_eq!(regular["schema_version"], 3);
    let public = success(scan(file, &["--fixed", "public", "--targets", "returns"]));
    assert_eq!(public["summary"]["targets"], 254);
    assert_eq!(public["summary"]["verified"], 0);
    let off = success(
        Command::new(super::super::super::BIN)
            .env(
                "DOVOD_LEMMAS",
                "linear,guarded,condzero,single,euclid,blackbox",
            )
            .args(["scan", file, "--no-solve", "--format", "json"])
            .output()
            .unwrap(),
    );
    assert_eq!(off["summary"]["verified"], 0);
    let proof = checked(file, &[]);
    assert_eq!(proof["steps"], json!([{"canonical":255},{"forward":1003}]));
    assert!(proof.to_string().len() < 300);
    let report = success(scan(file, &["--strong-proofs"]));
    assert_eq!(report["strong_proofs"], json!([proof]));
    success(strong(file, &["--from-scan"], Some(&report)));
}
