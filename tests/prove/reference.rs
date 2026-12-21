use super::*;

const SMALL: &str = "examples/certificates/div_u8.json";
const SPEC: &str = "examples/certificates/specs/div_u8.json";
const NESTED: &str = "examples/certificates/nested_u128.json";
const BRANCHES: &str = "examples/certificates/specs/nested_u128.json";

fn reference(file: &str, spec: &str, supplied: Option<&Value>) -> Output {
    function_proof("reference", file, &["--spec", spec], supplied)
}

fn load(file: &str) -> Circuit<F> {
    let v: Value = serde_json::from_slice(&std::fs::read(file).unwrap()).unwrap();
    let bytes = STANDARD.decode(v["bytecode"].as_str().unwrap()).unwrap();
    Program::<F>::deserialize_program(&bytes)
        .unwrap()
        .functions
        .remove(0)
}

fn rebind(proof: &Value, file: &str) -> Value {
    let mut copy = proof.clone();
    let digest = num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
    copy["statement"]["artifact_sha256"] = json!(format!("{digest:064x}"));
    copy
}

fn pair(file: &str, spec: &str) -> (Value, Value) {
    let proof = success(reference(file, spec, None));
    let receipt = success(reference(file, spec, Some(&proof)));
    assert_eq!(receipt["status"], "verified");
    assert_eq!(receipt["property"], "total_output_correctness_on_domain");
    assert_eq!(receipt["statement"], proof["statement"]);
    assert_eq!(receipt["statement"]["schema"], "dovod-reference-bn254-v1");
    let expected: Value = serde_json::from_slice(&std::fs::read(spec).unwrap()).unwrap();
    assert_eq!(receipt["statement"]["spec"], expected);
    (proof, receipt)
}

#[test]
fn reference_requires_both_existence_and_output_uniqueness() {
    let (p, r) = pair(SMALL, SPEC);
    assert_eq!(r["domain_size"], "65280");
    assert_eq!(r["constraint_checks"], 9);
    for column in ["constructions", "uniqueness"] {
        let mut bad = p.clone();
        bad[column] = json!([]);
        reject(reference(SMALL, SPEC, Some(&bad)));
    }
    for recipe in [
        json!({"kind":"slot","slot":3}),
        json!({"kind":"zero"}),
        json!({"kind":"slot","slot":99}),
        json!({"kind":"solve","row":9}),
        json!({"kind":"slot","slot":2,"trust":true}),
    ] {
        let mut bad = p.clone();
        bad["constructions"][0][1][1] = recipe;
        reject(reference(SMALL, SPEC, Some(&bad)));
    }
    for w in [0, 2, 3, 200] {
        let mut bad = p.clone();
        bad["constructions"][0][1][0] = json!(w);
        reject(reference(SMALL, SPEC, Some(&bad)));
    }
    // One possible output at every input does not establish that it is
    // the requested one. Nor does an empty solution set imply existence.
    for change in 0..4 {
        let mut c = load(SMALL);
        match change {
            0 => c.opcodes.push(range(0, 7)), // excludes x=128
            1 => c.opcodes.push(Opcode::AssertZero(Expression {
                q_c: F::one(),
                ..Default::default()
            })),
            2 => c.opcodes[10] = add(4, 2),   // unique q+1
            _ => c.opcodes.push(range(6, 7)), // excludes x=0,d=255
        }
        with_input(artifact(vec![c]), |f| {
            checked(f, &[]);
            reject(reference(f, SPEC, None));
            reject(reference(f, SPEC, Some(&rebind(&p, f))));
        });
    }
    // Keep a valid symbolic section while dropping uniqueness of the output.
    let mut c = load(SMALL);
    c.opcodes.pop();
    with_input(artifact(vec![c]), |f| {
        reject(reference(f, SPEC, None));
        reject(reference(f, SPEC, Some(&rebind(&p, f))));
    });
}

#[test]
fn invalid_spec_can_reject_before_reading_the_proof() {
    with_input(json!({}), |invalid| {
        let large = json!({"padding": "x".repeat(1024 * 1024)});
        let early = reference(SMALL, invalid, None);
        let supplied = reference(SMALL, invalid, Some(&large));
        assert_eq!(supplied.stderr, early.stderr);
        reject(early);
        reject(supplied);
    });
}

#[test]
fn reference_binds_specification_and_all_return_witnesses() {
    let (p, _) = pair(SMALL, SPEC);
    for change in 0..9 {
        let mut bad = p.clone();
        let s = &mut bad["statement"]["spec"];
        match change {
            0 => s["cases"][0]["outputs"][0][0] = json!("r"),
            1 => s["bits"] = json!(9),
            2 => s["inputs"] = json!([["y", 0], ["x", 1]]),
            3 => s["inputs"] = json!([["x", 0], ["y", 0]]),
            4 => s["cases"][0]["outputs"] = json!([]),
            5 => s["cases"][0]["divisions"] = json!([["x", "y", "q", "r"], ["x", "q", "a", "b"]]),
            6 => s["cases"][0]["divisions"] = json!([["x", "y", "q", "x"]]),
            7 => s["bits"] = json!(129),
            _ => s["cases"][0]["outputs"] = json!([["q", 4]]),
        }
        reject(reference(SMALL, SPEC, Some(&bad)));
        with_input(bad["statement"]["spec"].clone(), |other| {
            reject(reference(SMALL, other, None));
            reject(reference(SMALL, other, Some(&bad)));
        });
    }
    let mut c = load(SMALL);
    c.return_values.0.insert(W(5));
    with_input(artifact(vec![c]), |f| {
        reject(reference(f, SPEC, None));
        let mut s = p["statement"]["spec"].clone();
        s["cases"][0]["outputs"] = json!([["q", 2], ["r", 5]]);
        with_input(s, |other| {
            assert_eq!(pair(f, other).1["outputs"], 2);
        });
    });
}

#[test]
fn reference_checks_inactive_zero_and_all_selector_masks() {
    let (p, r) = pair(NESTED, BRANCHES);
    let n = num_bigint::BigUint::from(1u32) << 128usize;
    assert_eq!(
        r["domain_size"],
        (n.pow(3) + 3u32 * n.pow(2) * (&n - 1u32)).to_string()
    );
    assert_eq!(r["cases"], 4);
    let mut bad = p.clone();
    bad["constructions"].as_array_mut().unwrap().remove(1);
    reject(reference(NESTED, BRANCHES, Some(&bad)));
    let mut bad = p.clone();
    bad["constructions"].as_array_mut().unwrap().swap(0, 1);
    reject(reference(NESTED, BRANCHES, Some(&bad)));
    // y is allowed to be zero when x/y is not taken. A global nonzero
    // assumption would incorrectly validate this extra constraint.
    let mut c = load(NESTED);
    let mut inv = Expression {
        q_c: -F::one(),
        ..Default::default()
    };
    inv.push_multiplication_term(F::one(), W(3), W(6));
    c.opcodes.push(Opcode::AssertZero(inv));
    with_input(artifact(vec![c]), |f| {
        reject(reference(f, BRANCHES, None));
        let output = reference(f, BRANCHES, Some(&rebind(&p, f)));
        assert!(String::from_utf8_lossy(&output.stderr).contains("reference identity unproved"));
        reject(output);
    });
}

#[test]
fn reference_wide_limbs_and_unsupported_constraints() {
    let f = "examples/certificates/div_u128.json";
    let spec = "examples/certificates/specs/div_u128.json";
    let (p, receipt) = pair(f, spec);
    let n = num_bigint::BigUint::from(1u32) << 128usize;
    assert_eq!(receipt["domain_size"], (&n * (&n - 1u32)).to_string());
    for id in 4..8 {
        let mut bad = p.clone();
        bad["constructions"][0][id][1]["slot"] = json!(0);
        reject(reference(f, spec, Some(&bad)));
    }
    let mut c = load(f);
    use acir::circuit::opcodes::{BlackBoxFuncCall as B, FunctionInput as I};
    c.opcodes.push(Opcode::BlackBoxFuncCall(B::XOR {
        lhs: I::Witness(W(0)),
        rhs: I::Witness(W(0)),
        output: W(2),
        num_bits: 128,
    }));
    with_input(artifact(vec![c]), |other| {
        reject(reference(other, spec, None));
        reject(reference(other, spec, Some(&rebind(&p, other))));
    });
}

// Interpret the certificate numerically, independently of the symbolic
// product rules. Test both sides of the limb boundary and inactive zeros.
#[test]
fn reference_recipes_satisfy_concrete_acir_at_limb_boundaries() {
    use acir::circuit::opcodes::{BlackBoxFuncCall as B, FunctionInput as I};
    use std::collections::BTreeMap;
    let c = load(NESTED);
    let (proof, _) = pair(NESTED, BRANCHES);
    let eval = |e: &Expression<F>, v: &BTreeMap<W, F>| {
        let mut value = e.q_c;
        for &(k, x, y) in &e.mul_terms {
            value += k * v[&x] * v[&y];
        }
        for &(k, x) in &e.linear_combinations {
            value += k * v[&x];
        }
        value
    };
    let k = 1u128 << 64;
    let vals = [0, 1, 2, k - 1, k, k + 1, u128::MAX];
    let mut count = 0;
    for mask in 0..4usize {
        for x in vals {
            for y in vals {
                for z in vals {
                    let mut slots = vec![x, y, z];
                    let expected = if mask == 1 {
                        z
                    } else {
                        let d = if mask == 3 { y } else { z };
                        if d == 0 {
                            continue;
                        }
                        slots.extend([x / d, x % d]);
                        x / d
                    };
                    let mut values: BTreeMap<_, _> =
                        [(mask & 1) as u128, (mask >> 1) as u128, x, y, z, expected]
                            .into_iter()
                            .enumerate()
                            .map(|(i, a)| (W(i as u32), F::from(a)))
                            .collect();
                    for entry in proof["constructions"][mask].as_array().unwrap() {
                        let w = W(entry[0].as_u64().unwrap() as u32);
                        let r = &entry[1];
                        let arg = || slots[r["slot"].as_u64().unwrap() as usize];
                        let a = match r["kind"].as_str().unwrap() {
                            "zero" => F::zero(),
                            "slot" => F::from(arg()),
                            "inverse" if arg() == 0 => F::zero(),
                            "inverse" => F::from(arg()).inverse(),
                            "high" => F::from(arg() / k),
                            "low" => F::from(arg() % k),
                            "solve" => {
                                let Opcode::AssertZero(e) =
                                    &c.opcodes[r["row"].as_u64().unwrap() as usize]
                                else {
                                    unreachable!()
                                };
                                values.insert(w, F::zero());
                                let offset = eval(e, &values);
                                values.insert(w, F::one());
                                let slope = eval(e, &values) - offset;
                                assert!(!slope.is_zero());
                                -offset * slope.inverse()
                            }
                            _ => unreachable!(),
                        };
                        values.insert(w, a);
                    }
                    for op in &c.opcodes {
                        match op {
                            Opcode::AssertZero(e) => assert!(eval(e, &values).is_zero()),
                            Opcode::BlackBoxFuncCall(B::RANGE {
                                input: I::Witness(w),
                                num_bits,
                            }) => assert!(values[w].num_bits() <= *num_bits),
                            Opcode::BrilligCall { .. } => {}
                            _ => unreachable!(),
                        }
                    }
                    count += 1;
                }
            }
        }
    }
    assert_eq!(count, 1225);
}
