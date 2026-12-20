use super::*;

fn bind(proof: &Value, file: &str) -> Value {
    let mut copy = proof.clone();
    let digest = num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()));
    copy["statement"]["artifact_sha256"] = json!(format!("{digest:064x}"));
    copy
}

fn quotient(bits: u32) -> Circuit<F> {
    // w0 = w1*w2 + w3, w1 = w3+w4+1. Both rows are deliberately scaled.
    let mut sum = Expression::default();
    let k = F::from(7u32);
    sum.push_multiplication_term(k, W(2), W(1));
    sum.push_addition_term(k, W(3));
    sum.push_addition_term(-k, W(0));
    let mut bound = Expression {
        q_c: k,
        ..Default::default()
    };
    for w in [3, 4] {
        bound.push_addition_term(k, W(w));
    }
    bound.push_addition_term(-k, W(1));
    let mut c = circuit(
        vec![
            range(1, bits),
            range(2, bits),
            range(3, bits),
            range(4, bits),
            Opcode::AssertZero(sum),
            Opcode::AssertZero(bound),
        ],
        &[2, 3],
    );
    c.private_parameters.insert(W(1));
    c
}

#[test]
fn variable_quotient_requires_strict_remainder_and_no_wrap() {
    with_input(artifact(vec![quotient(8)]), |f| {
        let p = checked(f, &[]);
        assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v5");
        assert_eq!(p["steps"], json!([{"partition":[]}]));
        let mut old = p.clone();
        old["statement"]["schema"] = json!("dovod-strong-bn254-v4");
        reject(strong(f, &[], Some(&old)));
        // At n=d=2 the weak bound r<=d admits (1,0) and (0,2).
        let mut loose = quotient(8);
        let Opcode::AssertZero(e) = &mut loose.opcodes[5] else {
            unreachable!()
        };
        e.q_c = F::zero();
        let mut wrong = quotient(8);
        let Opcode::AssertZero(e) = &mut wrong.opcodes[4] else {
            unreachable!()
        };
        e.push_addition_term(F::from(7u32), W(3));
        let mut unbounded = quotient(8);
        unbounded.opcodes.remove(3);
        for c in [loose, wrong, unbounded, quotient(128)] {
            with_input(artifact(vec![c]), |other| {
                reject(strong(other, &[], None));
                reject(strong(other, &[], Some(&bind(&p, other))));
                assert_eq!(
                    success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                    0
                );
            });
        }
    });
}

#[test]
fn wide_quotient_checks_the_two_high_limbs() {
    let file = "examples/certificates/div_u128.json";
    let p = checked(file, &[]);
    assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v5");
    let v: Value = serde_json::from_slice(&std::fs::read(file).unwrap()).unwrap();
    let bytes = STANDARD.decode(v["bytecode"].as_str().unwrap()).unwrap();
    let program = Program::<F>::deserialize_program(&bytes).unwrap();
    let original = &program.functions[0];
    for change in 0..3 {
        let mut c = original.clone();
        match change {
            0 => {
                c.opcodes.remove(18);
            }
            1 => {
                let Opcode::AssertZero(e) = &mut c.opcodes[18] else {
                    unreachable!()
                };
                e.mul_terms[0] = (F::one(), W(8), W(9));
            }
            _ => {
                let Opcode::AssertZero(e) = &mut c.opcodes[13] else {
                    unreachable!()
                };
                e.q_c = F::one();
            }
        }
        with_input(artifact(vec![c]), |other| {
            reject(strong(other, &[], Some(&bind(&p, other))));
            assert_eq!(
                success(scan(other, &["--targets", "returns"]))["summary"]["verified"],
                0
            );
        });
    }
}

#[test]
fn partition_meets_all_branches_and_checks_selectors() {
    let f = "examples/certificates/nested_signed_div.json";
    let p = success(coverage(f, &[], None));
    assert_eq!(p["statement"]["schema"], "dovod-coverage-bn254-v4");
    success(coverage(f, &[], Some(&p)));
    reject(strong(f, &[], None));
    let last = p["steps"].as_array().unwrap().len() - 1;
    assert_eq!(p["steps"][last], json!({"partition":[0,1]}));
    for selectors in [
        json!([]),
        json!([0]),
        json!([1]),
        json!([0, 0]),
        json!([1, 0]),
        json!([0, 1, 2]),
        json!([0, 1, 999]),
        json!([0, 1, 2, 3, 4]),
    ] {
        let mut forged = p.clone();
        forged["steps"][last]["partition"] = selectors;
        reject(coverage(f, &[], Some(&forged)));
    }
    let report = success(scan(f, &["--coverage-proofs", "--local-proofs"]));
    assert_eq!(
        report["local_proofs"]["outputs"][0]["local_ref"]["schema"],
        "dovod-local-bn254-v9"
    );
    assert!(replay(
        f,
        &report,
        &["--local", "--witness", "5", "--from-scan"]
    ));
    assert!(replay(
        f,
        &success(prove(f, &["--shared"])),
        &["--local", "--witness", "5", "--from-prove"]
    ));
    assert_eq!(
        success(scan(f, &["--targets", "returns"]))["summary"]["verified"],
        1
    );
    assert_eq!(
        success(scan(f, &["--targets", "returns", "--fixed", "public"]))["summary"]["verified"],
        0
    );
    let off = success(
        Command::new(super::super::super::BIN)
            .env(
                "DOVOD_LEMMAS",
                "linear,guarded,condzero,single,euclid,blackbox,packing",
            )
            .args([
                "scan",
                f,
                "--no-solve",
                "--targets",
                "returns",
                "--format",
                "json",
            ])
            .output()
            .unwrap(),
    );
    assert_eq!(off["summary"]["verified"], 0);
}

#[test]
fn div_u8_reference_has_no_other_acir_solution() {
    // The full-domain existence check lives next to the ACIR evaluator.
    let p = checked("examples/certificates/div_u8.json", &[]);
    assert_eq!(p["statement"]["outputs"], 1);
    assert_eq!(p["statement"]["intermediates"], 4);
    assert_eq!(p["statement"]["schema"], "dovod-strong-bn254-v5");
}
