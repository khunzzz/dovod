use super::*;

fn field(n: i32) -> F {
    let v = F::from(n.unsigned_abs());
    if n < 0 { -v } else { v }
}

// x=1+2b+3c, y=x*x-b*x. Reuse b on both paths to test correlation.
// For shared bits b,c, (y-t)h=0 pins h exactly when t is outside the image.
fn bit_factor(t: i32, width: u32) -> Circuit<F> {
    let mut x = Expression {
        q_c: field(1),
        ..Default::default()
    };
    x.push_addition_term(field(2), W(0));
    x.push_addition_term(field(3), W(1));
    x.push_addition_term(field(-1), W(2));
    let mut y = Expression::default();
    y.push_multiplication_term(field(7), W(2), W(2));
    y.push_multiplication_term(field(-7), W(0), W(2));
    y.push_addition_term(field(-7), W(3));
    let mut gate = Expression::default();
    gate.push_multiplication_term(field(1), W(3), W(4));
    gate.push_addition_term(field(-t), W(4));
    let mut c = circuit(
        vec![
            range(0, width),
            range(1, 1),
            Opcode::AssertZero(gate),
            Opcode::AssertZero(y),
            Opcode::AssertZero(x),
        ],
        &[4],
    );
    c.private_parameters.insert(W(1));
    c
}

#[test]
fn finite_image_matches_exhaustive_bits_and_rejects_rebound_proofs() {
    let cases = (0..=36).map(|t| bit_factor(t, 1)).collect();
    with_input(artifact(cases), |f| {
        let report = success(scan(f, &["--strong-proofs"]));
        let proofs = report["strong_proofs"].as_array().unwrap();
        let actual: std::collections::BTreeSet<_> = proofs
            .iter()
            .map(|p| {
                let i = p["statement"]["circuit"].as_u64().unwrap() as i32;
                success(strong(f, &["--circuit", &i.to_string()], Some(p)));
                i
            })
            .collect();
        let expected = (0..=36)
            .filter(|&t| {
                !(0..=1).any(|b| {
                    (0..=1).any(|c| {
                        let x = 1 + 2 * b + 3 * c;
                        x * (x - b) == t
                    })
                })
            })
            .collect();
        assert_eq!(actual, expected);
        let plain = success(scan(f, &["--targets", "returns"]));
        let rows = plain["programs"][0]["circuits"].as_array().unwrap();
        assert_eq!(rows.len(), 37);
        for row in rows {
            let i = row["index"].as_u64().unwrap() as i32;
            let status = if expected.contains(&i) {
                "verified"
            } else {
                "unknown"
            };
            assert_eq!(row["targets"][0]["status"], status, "root {i}");
        }
    });
    with_input(artifact(vec![bit_factor(15, 1)]), |f| {
        let p = checked(f, &[]);
        // b=2,c=0 yields x=5,y=15 for the wider range.
        for c in [bit_factor(15, 2), bit_factor(30, 1)] {
            with_input(artifact(vec![c]), |other| {
                reject(strong(other, &[], None));
                reject(strong(other, &[], Some(&rebind(&p, other))));
            });
        }
    });
}

#[test]
fn joint_image_preserves_shared_bits_and_checks_simultaneous_roots() {
    // A=y-x-t, B=x*b-u. At A=B=0 the output is completely free.
    let make = |t, u: i32| {
        let mut c = bit_factor(t, 1);
        let Opcode::AssertZero(gate) = &mut c.opcodes[2] else {
            unreachable!()
        };
        gate.push_multiplication_term(field(-1), W(4), W(2));
        gate.push_multiplication_term(field(1), W(0), W(2));
        gate.q_c = field(-u);
        c
    };
    let mut cases = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for t in [-1, 0, 3, 10, 12, 24] {
        for u in 0..=6 {
            let free = (0..=1).any(|b| {
                (0..=1).any(|c| {
                    let x = 1 + 2 * b + 3 * c;
                    let y = x * (x - b);
                    y - x == t && x * b == u
                })
            });
            if !free {
                expected.insert(cases.len());
            }
            cases.push(make(t, u));
        }
    }
    with_input(artifact(cases), |f| {
        let report = success(scan(f, &["--strong-proofs"]));
        let mut actual = std::collections::BTreeSet::new();
        for p in report["strong_proofs"].as_array().unwrap() {
            let i = p["statement"]["circuit"].as_u64().unwrap() as usize;
            success(strong(f, &["--circuit", &i.to_string()], Some(p)));
            actual.insert(i);
        }
        assert_eq!(actual, expected);
        let plain = success(scan(f, &["--targets", "returns"]));
        for row in plain["programs"][0]["circuits"].as_array().unwrap() {
            let i = row["index"].as_u64().unwrap() as usize;
            assert_eq!(
                row["targets"][0]["status"],
                if expected.contains(&i) {
                    "verified"
                } else {
                    "unknown"
                },
                "case {i}"
            );
        }
    });
    with_input(artifact(vec![make(3, 6)]), |f| {
        let p = checked(f, &[]);
        with_input(artifact(vec![make(3, 3)]), |other| {
            reject(strong(other, &[], Some(&rebind(&p, other))));
        });
    });
}

#[test]
fn unshared_multiplier_only_pins_a_homogeneous_product() {
    // x=1+b with b a free bit. x*h=0 forces h=0, x*h=1 allows 1 or 1/2.
    let make = |rhs: i32, shift| {
        let mut x = Expression {
            q_c: field(shift),
            ..Default::default()
        };
        x.push_addition_term(field(1), W(1));
        x.push_addition_term(field(-1), W(2));
        let mut gate = Expression {
            q_c: field(-rhs),
            ..Default::default()
        };
        gate.push_multiplication_term(field(1), W(2), W(3));
        artifact(vec![circuit(
            vec![range(1, 1), Opcode::AssertZero(x), Opcode::AssertZero(gate)],
            &[3],
        )])
    };
    with_input(make(0, 1), |f| {
        let p = success(coverage(f, &[], None));
        assert_eq!(p["covered"], json!([3]));
        success(coverage(f, &[], Some(&p)));
        reject(strong(f, &[], None));
        for changed in [make(1, 1), make(0, 0)] {
            with_input(changed, |other| {
                reject(coverage(other, &[], Some(&rebind(&p, other))));
                assert_eq!(
                    success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                    0
                );
            });
        }
    });
}

#[test]
fn finite_ratio_groups_only_by_shared_inputs_and_replays() {
    // (1+s*u)h = (1+t*u)x + 1+v*u. x is shared, u is a free bit.
    // At u=0 we always get h=x+1, so a vacuous proof cannot pass here.
    let make = |s: i32, t: i32, v: i32, bit: bool| {
        let mut row = Expression {
            q_c: field(-1),
            ..Default::default()
        };
        row.push_addition_term(field(1), W(2));
        row.push_addition_term(field(-1), W(0));
        if v != 0 {
            row.push_addition_term(field(-v), W(1));
        }
        row.push_multiplication_term(field(s), W(1), W(2));
        if t != 0 {
            row.push_multiplication_term(field(-t), W(0), W(1));
        }
        let mut ops = vec![range(1, 1), Opcode::AssertZero(row)];
        if bit {
            ops.push(range(0, 1));
        }
        circuit(ops, &[2])
    };
    let mut cases = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for bit in [false, true] {
        for s in [-1, 1, 2] {
            for t in -1..=2 {
                for v in -1..=2 {
                    // A nonzero denominator gives a second affine function.
                    // At zero denominator any root of the numerator frees h.
                    let unique = if s == -1 {
                        if bit {
                            (0..=1).all(|x| (1 + t) * x + 1 + v != 0)
                        } else {
                            t == -1 && v != -1
                        }
                    } else {
                        t == s && v == s
                    };
                    if unique {
                        expected.insert(cases.len());
                    }
                    cases.push(make(s, t, v, bit));
                }
            }
        }
    }
    with_input(artifact(cases), |f| {
        let plain = success(scan(f, &["--targets", "returns"]));
        let got: std::collections::BTreeSet<_> = plain["programs"][0]["circuits"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|row| row["targets"][0]["status"] == "verified")
            .map(|row| row["index"].as_u64().unwrap() as usize)
            .collect();
        assert_eq!(got, expected);
        let report = success(scan(f, &["--coverage-proofs"]));
        let mut covered = std::collections::BTreeSet::new();
        for p in report["coverage_proofs"].as_array().unwrap() {
            let i = p["statement"]["circuit"].as_u64().unwrap() as usize;
            let receipt = success(coverage(f, &["--circuit", &i.to_string()], Some(p)));
            if receipt["covered"].as_array().unwrap().contains(&json!(2)) {
                covered.insert(i);
            }
        }
        assert_eq!(covered, expected);
    });
    with_input(artifact(vec![make(2, 2, 2, false)]), |f| {
        let proof = success(coverage(f, &[], None));
        assert_eq!(proof["covered"], json!([2]));
        reject(strong(f, &[], None));
        let mut unshared_x = make(2, 2, 2, false);
        unshared_x.private_parameters = [W(1)].into();
        for c in [make(2, 1, 2, false), make(-1, -1, -1, false), unshared_x] {
            with_input(artifact(vec![c]), |other| {
                reject(coverage(other, &[], Some(&rebind(&proof, other))));
                assert_eq!(
                    success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                    0
                );
            });
        }
    });
}

#[test]
fn gap_uses_affine_consequences_without_dropping_possible_branches() {
    // x+y=2+8u, x-y=2+8v, w=x². The two rows together determine
    // x=2+4(u+v), y=4(u-v). For three-bit x,y the possible w are
    // 4 and 36. A single surviving assignment with w=t leaves h free.
    let make = |t: i32, width, reverse: bool| {
        let pair = |sign, bit| {
            let mut r = Expression {
                q_c: field(-2),
                ..Default::default()
            };
            r.push_addition_term(field(1), W(0));
            r.push_addition_term(field(sign), W(1));
            r.push_addition_term(field(-8), W(bit));
            Opcode::AssertZero(r)
        };
        let mut square = Expression::default();
        square.push_multiplication_term(field(1), W(0), W(0));
        square.push_addition_term(field(-1), W(4));
        let mut product = Expression::default();
        product.push_multiplication_term(field(1), W(4), W(5));
        if t != 0 {
            product.push_addition_term(field(-t), W(5));
        }
        let mut ops = vec![
            range(0, width),
            range(1, 3),
            range(2, 1),
            range(3, 1),
            pair(1, 2),
            pair(-1, 3),
            Opcode::AssertZero(square),
            Opcode::AssertZero(product),
        ];
        if reverse {
            ops.reverse();
        }
        circuit(ops, &[5])
    };
    let mut cases = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for reverse in [false, true] {
        for width in 2..=4 {
            for t in [0, 1, 4, 9, 25, 36, 49, 100, 121] {
                let possible = (0..1 << width).any(|x| {
                    (0..8).any(|y| {
                        [2, 10].contains(&(x + y)) && [2, 10].contains(&(x - y)) && x * x == t
                    })
                });
                if !possible {
                    expected.insert(cases.len());
                }
                cases.push(make(t, width, reverse));
            }
        }
    }
    with_input(artifact(cases), |f| {
        let report = success(scan(f, &["--coverage-proofs"]));
        let mut got = std::collections::BTreeSet::new();
        for p in report["coverage_proofs"].as_array().unwrap() {
            if p["covered"].as_array().unwrap().contains(&json!(5)) {
                let i = p["statement"]["circuit"].as_u64().unwrap() as usize;
                success(coverage(f, &["--circuit", &i.to_string()], Some(p)));
                got.insert(i);
            }
        }
        assert_eq!(got, expected);
    });
    with_input(artifact(vec![make(100, 3, false)]), |f| {
        let p = success(coverage(f, &[], None));
        assert!(p["covered"].as_array().unwrap().contains(&json!(5)));
        with_input(artifact(vec![make(100, 4, false)]), |other| {
            reject(coverage(other, &[], Some(&rebind(&p, other))));
        });
    });
}

#[test]
fn gap_can_fix_the_target_inside_the_zero_branch_only() {
    // x*h=0 and h=(x-t)*u+x²+1. If t=0, h is 1 at x=0 and 0
    // elsewhere. u is free at x=0. For t!=0 the output is free there.
    let make = |t: i32| {
        let mut gate = Expression::default();
        gate.push_multiplication_term(field(1), W(0), W(2));
        let mut eq = Expression {
            q_c: field(1),
            ..Default::default()
        };
        eq.push_multiplication_term(field(1), W(0), W(1));
        eq.push_multiplication_term(field(1), W(0), W(0));
        eq.push_addition_term(field(-1), W(2));
        if t != 0 {
            eq.push_addition_term(field(-t), W(1));
        }
        artifact(vec![circuit(
            vec![
                range(0, 8),
                Opcode::AssertZero(gate),
                Opcode::AssertZero(eq),
            ],
            &[2],
        )])
    };
    with_input(make(0), |f| {
        let p = success(coverage(f, &[], None));
        assert_eq!(p["covered"], json!([2]));
        success(coverage(f, &[], Some(&p)));
        reject(strong(f, &[], None));
        assert_eq!(
            success(scan(f, &["--targets", "returns", "--fixed", "public"]))["summary"]["verified"],
            0
        );
        for t in [-1, 1, 2] {
            with_input(make(t), |other| {
                reject(coverage(other, &[], Some(&rebind(&p, other))));
                reject(coverage(other, &[], None));
                assert_eq!(
                    success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                    0
                );
            });
        }
    });
}

#[test]
fn gap_propagates_only_forced_digits_at_a_zero_pivot() {
    // x*h+z=1, x*z=0. At x=0, h is free but we must have
    // A*a+B*b=t and a!=k. A single surviving pair is enough to
    // refute equality, even if the first integer lift violates a!=k.
    let make = |a: F, b: F, t: i32, k: i32| {
        let mut relation = Expression {
            q_c: field(-t),
            ..Default::default()
        };
        relation.push_addition_term(a, W(1));
        relation.push_addition_term(b, W(2));
        relation.push_addition_term(field(-1), W(0));
        let mut guard = Expression {
            q_c: field(-1),
            ..Default::default()
        };
        guard.push_multiplication_term(field(1), W(1), W(3));
        if k != 0 {
            guard.push_addition_term(field(-k), W(3));
        }
        let mut inv = Expression {
            q_c: field(-1),
            ..Default::default()
        };
        inv.push_multiplication_term(field(1), W(0), W(5));
        inv.push_addition_term(field(1), W(4));
        let mut zero = Expression::default();
        zero.push_multiplication_term(field(1), W(0), W(4));
        circuit(
            vec![
                range(1, 2),
                range(2, 2),
                Opcode::AssertZero(guard),
                Opcode::AssertZero(relation),
                Opcode::AssertZero(inv),
                Opcode::AssertZero(zero),
            ],
            &[5],
        )
    };
    let mut cases = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for (a, b) in [(3, 5), (-3, 5), (3, -5), (-6, -2), (2, 1)] {
        for t in -24..=24 {
            if !(0..4).any(|x| x != 1 && (0..4).any(|y| a * x + b * y == t)) {
                expected.insert(cases.len());
            }
            cases.push(make(field(a), field(b), t, 1));
        }
    }
    with_input(artifact(cases), |f| {
        let plain = success(scan(f, &["--targets", "returns"]));
        let verified: std::collections::BTreeSet<_> = plain["programs"][0]["circuits"]
            .as_array()
            .unwrap()
            .iter()
            .filter(|c| c["targets"][0]["status"] == "verified")
            .map(|c| c["index"].as_u64().unwrap() as usize)
            .collect();
        assert_eq!(verified, expected);
        let report = success(scan(f, &["--coverage-proofs"]));
        let mut got = std::collections::BTreeSet::new();
        for p in report["coverage_proofs"].as_array().unwrap() {
            if p["covered"].as_array().unwrap().contains(&json!(5)) {
                got.insert(p["statement"]["circuit"].as_u64().unwrap() as usize);
            }
        }
        assert_eq!(got, expected);
    });
    with_input(artifact(vec![make(field(3), field(5), 3, 1)]), |f| {
        let proof = success(coverage(f, &[], None));
        assert!(proof["covered"].as_array().unwrap().contains(&json!(5)));
        success(coverage(f, &[], Some(&proof)));
        for bad in [
            make(field(3), field(5), 3, 0),
            make(field(2), field(1), 2, 1),
            // ((p-1)/2)*2 + 1 = p. The first lift gives a=b=0.
            make(-field(2).inverse(), field(1), 0, 0),
        ] {
            with_input(artifact(vec![bad]), |other| {
                reject(coverage(other, &[], Some(&rebind(&proof, other))));
                let report = success(scan(other, &["--coverage-proofs"]));
                assert!(
                    report["coverage_proofs"]
                        .as_array()
                        .unwrap()
                        .iter()
                        .all(|p| !p["covered"].as_array().unwrap().contains(&json!(5)))
                );
            });
        }
    });
}

#[test]
fn cap_product_exclusion_requires_the_gate_and_both_operand_bounds() {
    // d=(p-1)/3, xy=d*q+r, z=[q=3], z*r=0. At q=3 this requires
    // xy=-1, impossible for two small unsigned operands. x=y=0, q=r=0
    // gives a solution, so the positive case is not vacuous.
    let make = |gate: bool, bounded: bool, offset: i32| {
        let mut div = Expression {
            q_c: field(offset),
            ..Default::default()
        };
        div.push_multiplication_term(field(1), W(0), W(1));
        div.push_addition_term(field(3).inverse(), W(2));
        div.push_addition_term(field(-1), W(3));
        let mut inv = Expression {
            q_c: field(-1),
            ..Default::default()
        };
        inv.push_multiplication_term(field(-1), W(2), W(5));
        inv.push_addition_term(field(3), W(5));
        inv.push_addition_term(field(1), W(4));
        let mut test = Expression::default();
        test.push_multiplication_term(field(-1), W(2), W(4));
        test.push_addition_term(field(3), W(4));
        let mut ops = vec![
            range(0, 8),
            range(2, 2),
            range(3, 2),
            Opcode::AssertZero(div),
            Opcode::AssertZero(inv),
            Opcode::AssertZero(test),
        ];
        if bounded {
            ops.push(range(1, 8));
        }
        if gate {
            let mut eq = Expression::default();
            eq.push_multiplication_term(field(1), W(3), W(4));
            ops.push(Opcode::AssertZero(eq));
        }
        let mut c = circuit(ops, &[5]);
        c.private_parameters.insert(W(1));
        artifact(vec![c])
    };
    with_input(make(true, true, 0), |f| {
        let p = checked(f, &[]);
        // All controls allow q=3, z=1 and arbitrary h. Use xy=0,r=1
        // without the gate, xy=-1,r=0 without a bound, or xy=0,r=0
        // with offset=-1 (the interval touches zero). At the other
        // endpoint, x=y=255 and r=0 make the lifted sum exactly p.
        for bad in [
            make(false, true, 0),
            make(true, false, 0),
            make(true, true, -1),
            make(true, true, -1 - 255 * 255),
        ] {
            with_input(bad, |other| {
                reject(strong(other, &[], Some(&rebind(&p, other))));
                reject(strong(other, &[], None));
                assert_eq!(
                    success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                    0
                );
                let report = success(scan(other, &["--coverage-proofs"]));
                let targets = report["programs"][0]["circuits"][0]["targets"]
                    .as_array()
                    .unwrap();
                let output = targets.iter().find(|t| t["witness_index"] == 5).unwrap();
                assert_eq!(output["status"], "unknown");
            });
        }
    });
}

#[test]
fn cap_substitutes_complete_tables_and_keeps_the_last_product() {
    // q <= 3, x < 8, y=1+2b. At q=3 the product must equal t.
    // Every t has a solution with q=x=b=h=0, d=-t/3. Only x=7
    // and the last assignment b=1 allow q=3 at t=21.
    let make = |t: i32| {
        let mut y = Expression {
            q_c: field(1),
            ..Default::default()
        };
        y.push_addition_term(field(2), W(1));
        y.push_addition_term(field(-1), W(4));
        let mut product = Expression {
            q_c: field(-t),
            ..Default::default()
        };
        product.push_multiplication_term(field(1), W(0), W(4));
        product.push_multiplication_term(field(1), W(2), W(3));
        product.push_addition_term(field(-3), W(3));
        let mut gate = Expression::default();
        gate.push_multiplication_term(field(1), W(2), W(5));
        gate.push_addition_term(field(-3), W(5));
        let mut c = circuit(
            vec![
                range(0, 3),
                range(1, 1),
                range(2, 2),
                Opcode::AssertZero(product),
                Opcode::AssertZero(gate),
                Opcode::AssertZero(y),
            ],
            &[5],
        );
        c.private_parameters.extend([W(1), W(2), W(3)]);
        c
    };
    let expected: Vec<_> = (-1..=23)
        .filter(|&t| !(0..8).any(|x| (0..2).any(|b| x * (1 + 2 * b) == t)))
        .map(|t| (t + 1) as u64)
        .collect();
    with_input(artifact((-1..=23).map(make).collect()), |file| {
        let plain = success(scan(file, &["--targets", "returns"]));
        let rows = plain["programs"][0]["circuits"].as_array().unwrap();
        assert_eq!(rows.len(), 25);
        for row in rows {
            let i = row["index"].as_u64().unwrap();
            let status = if expected.contains(&i) {
                "verified"
            } else {
                "unknown"
            };
            assert_eq!(row["targets"][0]["status"], status, "case {i}");
        }
        let report = success(scan(file, &["--strong-proofs"]));
        let mut got = Vec::new();
        for proof in report["strong_proofs"].as_array().unwrap() {
            let i = proof["statement"]["circuit"].as_u64().unwrap();
            success(strong(file, &["--circuit", &i.to_string()], Some(proof)));
            got.push(i);
        }
        got.sort_unstable();
        assert_eq!(got, expected);
    });
    with_input(artifact(vec![make(22)]), |file| {
        let proof = checked(file, &[]);
        with_input(artifact(vec![make(21)]), |other| {
            reject(strong(other, &[], Some(&rebind(&proof, other))));
        });
    });
}

#[test]
fn finite_ratio_filters_roots_with_bounds_and_proves_the_selector() {
    // (1-u)h = 3x+5y-t. For u=0 every input has a solution. At any
    // reachable t, u=1 is also possible and leaves h unconstrained.
    let make = |t, width| {
        let mut row = Expression {
            q_c: field(t),
            ..Default::default()
        };
        row.push_addition_term(field(-3), W(0));
        row.push_addition_term(field(-5), W(1));
        row.push_addition_term(field(1), W(3));
        row.push_multiplication_term(field(-1), W(2), W(3));
        let mut c = circuit(
            vec![
                range(0, width),
                range(1, width),
                range(2, 1),
                Opcode::AssertZero(row),
            ],
            &[3],
        );
        c.private_parameters.insert(W(1));
        c
    };
    let mut cases = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for t in -1..=57 {
        if !(0..8).any(|x| (0..8).any(|y| 3 * x + 5 * y == t)) {
            expected.insert(cases.len());
        }
        cases.push(make(t, 3));
    }
    with_input(artifact(cases), |f| {
        let plain = success(scan(f, &["--targets", "all"]));
        for row in plain["programs"][0]["circuits"].as_array().unwrap() {
            let i = row["index"].as_u64().unwrap() as usize;
            let status = if expected.contains(&i) {
                "verified"
            } else {
                "unknown"
            };
            assert_eq!(row["targets"].as_array().unwrap().len(), 2);
            for target in row["targets"].as_array().unwrap() {
                assert_eq!(target["status"], status, "case {i}: {target}");
            }
        }
        let report = success(scan(f, &["--strong-proofs"]));
        let mut got = std::collections::BTreeSet::new();
        for p in report["strong_proofs"].as_array().unwrap() {
            let i = p["statement"]["circuit"].as_u64().unwrap() as usize;
            success(strong(f, &["--circuit", &i.to_string()], Some(p)));
            got.insert(i);
        }
        assert_eq!(got, expected);
    });
    with_input(artifact(vec![make(55, 3)]), |f| {
        let proof = checked(f, &[]);
        // 55 = 3*10 + 5*5 becomes reachable when the range is widened.
        with_input(artifact(vec![make(55, 4)]), |other| {
            reject(strong(other, &[], Some(&rebind(&proof, other))));
            reject(strong(other, &[], None));
        });
    });
}

#[test]
fn finite_ratio_keeps_every_coefficient_and_bit() {
    // (1+sum b)h=(1+sum b)(x-y+3). x,y are arbitrary shared field elements.
    let make = |n: u32, changed: bool| {
        let mut row = Expression {
            q_c: field(-3),
            ..Default::default()
        };
        for (k, w) in [(1, 2), (-1, 0), (1, 1)] {
            row.push_addition_term(field(k), W(w));
        }
        let mut ops = vec![];
        for i in 0..n {
            let b = W(i + 3);
            ops.push(range(i + 3, 1));
            row.push_addition_term(field(-3), b);
            row.push_multiplication_term(field(1), b, W(2));
            row.push_multiplication_term(field(-1), W(0), b);
            row.push_multiplication_term(field(1), b, W(1));
            if changed && i + 1 == n {
                row.push_multiplication_term(field(-1), W(1), b);
            }
        }
        ops.push(Opcode::AssertZero(row));
        let mut c = circuit(ops, &[2]);
        c.private_parameters.insert(W(1));
        artifact(vec![c])
    };
    with_input(make(8, false), |f| {
        let p = success(coverage(f, &[], None));
        assert_eq!(p["covered"], json!([2]));
        success(coverage(f, &[], Some(&p)));
        assert_eq!(
            success(scan(f, &["--targets", "returns", "--fixed", "public"]))["summary"]["verified"],
            0
        );
        for n in [8, 9] {
            // x=0, y=1: the last bit alone changes the implied value of h.
            with_input(make(n, true), |other| {
                reject(coverage(other, &[], Some(&rebind(&p, other))));
                assert_eq!(
                    success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                    0
                );
            });
        }
    });
}

#[test]
fn finite_image_never_drops_an_extra_bit_or_repeated_term() {
    let make = |n: u32, repeated: bool| {
        let mut ops: Vec<_> = (0..n).map(|i| range(i, 1)).collect();
        let mut x = Expression {
            q_c: field(1),
            ..Default::default()
        };
        for i in 0..n {
            x.push_addition_term(field(if i < 8 { 2 } else { 1 }), W(i));
        }
        x.push_addition_term(field(-1), W(9));
        if repeated {
            // 2*x=1+2*sum+b0 has x=2 at b0=1 and all other bits zero.
            x.push_addition_term(field(-1), W(9));
            x.push_addition_term(field(1), W(0));
        }
        let mut gate = Expression::default();
        gate.push_multiplication_term(F::one(), W(9), W(10));
        gate.push_addition_term(field(-2), W(10));
        ops.extend([Opcode::AssertZero(x), Opcode::AssertZero(gate)]);
        let mut c = circuit(ops, &[10]);
        c.private_parameters.extend((1..n).map(W));
        artifact(vec![c])
    };
    with_input(make(8, false), |f| {
        let proof = checked(f, &[]);
        for case in [make(9, false), make(8, true)] {
            with_input(case, |other| {
                reject(strong(other, &[], Some(&rebind(&proof, other))));
                reject(strong(other, &[], None));
                assert_eq!(
                    success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                    0
                );
            });
        }
    });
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

// Let B=2^bits and H=B/2. F(x,y,z)=x+B*y-B*H*z, with z a bit.
// For z=0 the integer is in [0,B^2). For z=1 the last range check
// enforces y<H, so its representative is in [p-B*H,p).
fn mixed_digits(bits: u32, scale: F, loose: bool) -> Circuit<F> {
    let b = (0..bits).fold(F::one(), |n, _| n + n);
    let h = b * field(2).inverse();
    let mut pack = Expression::default();
    for (w, k) in [(3, -b * h), (0, -F::one()), (2, b), (1, F::one())] {
        pack.push_addition_term(scale * k, W(w));
    }
    let mut guard = Expression::default();
    guard.push_addition_term(F::one(), W(2));
    guard.push_addition_term(if loose { h - F::one() } else { h }, W(3));
    guard.push_addition_term(-F::one(), W(4));
    circuit(
        vec![
            range(1, bits),
            range(2, bits),
            range(3, 1),
            range(4, bits),
            Opcode::AssertZero(pack),
            Opcode::AssertZero(guard),
        ],
        &[1, 2, 3],
    )
}

#[test]
fn canonical_mixed_weights_reject_the_first_excess_after_rebinding() {
    for (bits, factor) in [(4, 1), (9, -3), (64, 11), (100, -1)] {
        let make = |loose| artifact(vec![mixed_digits(bits, field(factor), loose)]);
        with_input(make(false), |f| {
            let proof = checked(f, &[]);
            assert_eq!(proof["steps"][0], json!({"canonical":4}));
            let cov = success(coverage(f, &[], None));
            success(coverage(f, &[], Some(&cov)));
            let summary = success(scan(f, &["--no-refine"]));
            assert_eq!(summary["summary"]["verified"], 4);
            let mut wrong_row = proof.clone();
            wrong_row["steps"][0] = json!({"canonical":5});
            reject(strong(f, &[], Some(&wrong_row)));
            // Reducing the shift by one admits both (0,0,0,0) and
            // (0,H,1,B-1) at input zero. The first excess is essential.
            with_input(make(true), |other| {
                reject(strong(other, &[], None));
                reject(strong(other, &[], Some(&rebind(&proof, other))));
                reject(coverage(other, &[], Some(&rebind(&cov, other))));
                let summary = success(scan(other, &["--no-refine"]));
                assert_eq!(summary["summary"]["verified"], 0);
            });
        });
    }
}

#[test]
fn canonical_interval_matches_enumeration_for_small_and_large_ranges() {
    // Enumerate the actual digits y,z of the two branches. The low digit
    // x fills a whole block [0,B), so blocks intersect exactly when the
    // values y-H*z coincide. All integer differences are smaller than p.
    let mut programs = vec![];
    let mut expected = std::collections::BTreeSet::new();
    for bits in [4, 8, 9, 10] {
        let b = 1 << bits;
        let h = b / 2;
        for shift in [1, h - 1, h, h + 1, b - 1] {
            let mut seen = std::collections::BTreeSet::new();
            let unique = (0..=1).all(|z| {
                (0..b)
                    .filter(|&y| y + shift * z < b)
                    .all(|y| seen.insert(y - h * z))
            });
            for factor in [-3, 1, 11] {
                let mut c = mixed_digits(bits, field(factor), false);
                let Opcode::AssertZero(guard) = &mut c.opcodes[5] else {
                    unreachable!()
                };
                for (k, w) in &mut guard.linear_combinations {
                    if *w == W(3) {
                        *k = field(shift);
                    }
                }
                let id = programs.len();
                if unique {
                    expected.insert(id);
                }
                let mut v = artifact(vec![c]);
                v["name"] = json!(format!("interval_{id}"));
                programs.push(v);
            }
        }
    }
    assert_eq!((programs.len(), expected.len()), (60, 36));
    with_input(json!({"name":"intervals","functions":programs}), |f| {
        let result = success(scan(f, &["--strong-proofs", "--no-refine"]));
        let proofs = result["strong_proofs"].as_array().unwrap();
        let actual: std::collections::BTreeSet<_> = proofs
            .iter()
            .map(|p| p["statement"]["program"].as_u64().unwrap() as usize)
            .collect();
        assert_eq!(actual, expected);
        for (id, program) in result["programs"].as_array().unwrap().iter().enumerate() {
            let targets = program["circuits"][0]["targets"].as_array().unwrap();
            assert_eq!(targets.len(), 4);
            for target in targets {
                // The low digit is unique even when the two blocks overlap.
                if expected.contains(&id) || target["witness_index"] != 1 {
                    assert_eq!(target["status"] == "verified", expected.contains(&id));
                }
            }
        }
    });
}

#[test]
fn canonical_prefix_bit_needs_a_bound_and_a_constant() {
    // Replace z in the guard by the carry b of z+t=2*b+r. For t=1,
    // z=1 forces b=1 only if r is a bit. A shared private parameter
    // cannot be substituted for the actual constant t=1.
    let mut c = mixed_digits(64, field(1), false);
    let Opcode::AssertZero(guard) = &mut c.opcodes[5] else {
        unreachable!()
    };
    for (_, w) in &mut guard.linear_combinations {
        if *w == W(3) {
            *w = W(5);
        }
    }
    let mut carry = Expression::default();
    for (w, k) in [(3, 1), (7, 1), (5, -2), (6, -1)] {
        carry.push_addition_term(field(k), W(w));
    }
    let mut unit = Expression {
        q_c: -F::one(),
        ..Default::default()
    };
    unit.push_addition_term(F::one(), W(7));
    c.opcodes.extend([
        range(5, 1),
        range(6, 1),
        Opcode::AssertZero(carry),
        Opcode::AssertZero(unit),
    ]);
    with_input(artifact(vec![c.clone()]), |f| {
        let proof = checked(f, &[]);
        assert!(
            proof["steps"]
                .as_array()
                .unwrap()
                .iter()
                .any(|s| s.get("canonical").is_some())
        );
        let mut wide = c.clone();
        wide.opcodes[7] = range(6, 2);
        let mut shared = c.clone();
        shared.opcodes.pop();
        shared.private_parameters.insert(W(7));
        for bad in [wide, shared] {
            with_input(artifact(vec![bad]), |other| {
                reject(strong(other, &[], None));
                reject(strong(other, &[], Some(&rebind(&proof, other))));
            });
        }
    });
}

#[test]
fn canonical_gapped_weights_require_the_last_guard() {
    // The seven allowed integer sums are 0,1,3,4,p-4,p-3,p-1.
    // Removing the final guard lets all three bits be one, summing to p.
    let mut pack = Expression::default();
    for (w, k) in [(2, 3), (1, 1), (3, -4), (0, -1)] {
        pack.push_addition_term(field(k), W(w));
    }
    let mut product = Expression::default();
    product.push_multiplication_term(F::one(), W(1), W(2));
    product.push_addition_term(-F::one(), W(4));
    let mut guard = Expression::default();
    guard.push_multiplication_term(F::one(), W(4), W(3));
    let mut ops = vec![
        range(1, 1),
        range(2, 1),
        range(3, 1),
        Opcode::AssertZero(pack),
        Opcode::AssertZero(product),
        Opcode::AssertZero(guard),
    ];
    with_input(artifact(vec![circuit(ops.clone(), &[1])]), |f| {
        let proof = checked(f, &[]);
        assert_eq!(proof["steps"][0], json!({"canonical":3}));
        ops.pop();
        with_input(artifact(vec![circuit(ops, &[1])]), |other| {
            reject(strong(other, &[], Some(&rebind(&proof, other))));
            reject(strong(other, &[], None));
        });
    });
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
