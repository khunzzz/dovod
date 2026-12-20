use super::*;

const CHOOSE: &str = "examples/certificates/choose.json";
const CHOOSE_TEXT: &str = "examples/certificates/choose/src/main.nr";
const ID_TEXT: &str = "examples/certificates/identity/src/main.nr";

fn source(file: &str, text: &str, proof: Option<&Value>) -> Output {
    function_proof("source", file, &[text], proof)
}

fn with_source(text: &str, check: impl FnOnce(&str)) {
    with_input(Value::Null, |file| {
        std::fs::write(file, text).unwrap();
        check(file);
    });
}

fn digest(file: &str) -> String {
    format!(
        "{:064x}",
        num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(file).unwrap()))
    )
}

fn checked_source(file: &str, text: &str) -> Value {
    let p = success(source(file, text, None));
    let r = success(source(file, text, Some(&p)));
    assert_eq!(r["statement"], p["statement"]);
    assert_eq!(r["status"], "verified");
    assert_eq!(r["property"], "total_output_agreement_with_source");
    assert_eq!(r["statement"]["schema"], "dovod-source-bn254-v1");
    assert_eq!(r["statement"]["artifact_sha256"], digest(file));
    assert_eq!(r["statement"]["source_sha256"], digest(text));
    assert_eq!(r["statement"]["fixed"], "all-params");
    p
}

#[test]
fn source_rejects_a_shared_offset_even_when_two_artifacts_agree() {
    with_input(artifact(vec![circuit(vec![add(0, 1)], &[1])]), |f| {
        let pair = function_proof("equivalent", f, &[f], None);
        let receipt = success(function_proof("equivalent", f, &[f], Some(&success(pair))));
        assert_eq!(receipt["status"], "verified");
        with_source("fn main(x: Field) -> pub Field { x + 1 }", |text| {
            let mut proof = checked_source(f, text);
            reject(source(f, ID_TEXT, None));
            proof["statement"]["source_sha256"] = json!(digest(ID_TEXT));
            reject(source(f, ID_TEXT, Some(&proof)));
        });
        with_source("fn main(x: Field) -> pub Field { x + 1 * 2 - 1 }", |s| {
            checked_source(f, s);
        });
    });
}

#[test]
fn source_binds_visibility_domain_and_raw_bytes() {
    let p = checked_source(CHOOSE, CHOOSE_TEXT);
    let alternative = "examples/certificates/select_square/src/main.nr";
    checked_source(CHOOSE, alternative);
    reject(source(CHOOSE, alternative, Some(&p)));
    let file = "examples/certificates/select_square.json";
    reject(source(file, CHOOSE_TEXT, Some(&p)));
    for (field, value) in [
        ("public", json!(true)),
        ("boolean", json!(false)),
        ("witness", json!(1)),
        ("index", json!(0)),
        ("name", json!("z")),
    ] {
        let mut bad = p.clone();
        bad["statement"]["inputs"][0][field] = value;
        reject(source(CHOOSE, CHOOSE_TEXT, Some(&bad)));
    }
    let mut bad = p.clone();
    bad["steps"] = json!([]);
    reject(source(CHOOSE, CHOOSE_TEXT, Some(&bad)));
    let cubic = "examples/certificates/cubic.json";
    checked_source(cubic, "examples/certificates/cubic_expanded/src/main.nr");
    with_source(
        "fn main(x: Field, b: Field) -> pub Field { x*x*x+x*b+7 }",
        |s| {
            reject(source(cubic, s, None));
        },
    );
    let text = std::fs::read_to_string(CHOOSE_TEXT).unwrap();
    for changed in [
        text.replace("bool", "pub bool"),
        text.replace("x * x", "x + x"),
        text.replace("if b", "if x"),
    ] {
        with_source(&changed, |s| reject(source(CHOOSE, s, None)));
    }
}

#[test]
fn source_replays_all_rows_and_all_returns() {
    let mut c = circuit(vec![add(0, 1), add(1, 2)], &[1, 2]);
    let spec = "fn main(x: Field) -> pub (Field, Field) { (x+1,x+2) }";
    with_source(spec, |text| {
        with_input(artifact(vec![c.clone()]), |file| {
            let mut p = checked_source(file, text);
            with_source(&spec.replace("x+2", "x+3"), |s| {
                reject(source(file, s, None))
            });
            with_source(&spec.replace("x+1,x+2", "x+2,x+1"), |s| {
                reject(source(file, s, None))
            });
            c.opcodes.push(Opcode::AssertZero(Expression {
                q_c: F::one(),
                ..Default::default()
            }));
            with_input(artifact(vec![c.clone()]), |changed| {
                p["statement"]["artifact_sha256"] = json!(digest(changed));
                reject(source(changed, text, Some(&p)));
                reject(source(changed, text, None));
            });
        });
    });
    with_input(artifact(vec![circuit(vec![], &[1])]), |f| {
        reject(source(f, ID_TEXT, None))
    });
    with_input(
        artifact(vec![circuit(vec![range(0, 1), add(0, 1)], &[1])]),
        |f| {
            with_source("fn main(x: Field) -> pub Field { x+1 }", |s| {
                reject(source(f, s, None))
            });
            with_source("fn main(x: bool) -> pub Field { (x as Field)+1 }", |s| {
                checked_source(f, s);
            });
        },
    );
}

#[test]
fn source_unrolls_assignments_in_order_and_rejects_unparsed_text() {
    let file = "examples/certificates/identity.json";
    let header = "fn main(x: Field) -> pub Field";
    let array = "fn main(x: [Field; 1]) -> pub Field";
    with_source(
        &format!("{array} {{ let mut a: Field = 1; for i in 0..1 {{ a = a * x[i]; }} a }}"),
        |s| {
            checked_source(file, s);
        },
    );
    for n in [2, 3, 4] {
        let body = format!(
            "let mut a = x; let mut b: Field = 0; for _ in 0..{n} {{ a = a+1; b = a-3; }} b"
        );
        with_source(&format!("{header} {{ {body} }}"), |s| {
            if n == 3 {
                checked_source(file, s);
            } else {
                reject(source(file, s, None));
            }
        });
    }
    for body in [
        "x } fn other() { x",
        "assert(x == 1); x",
        "let x = x; x",
        "let a = x; a = x; a",
        "x = x; x",
        "let mut a = x; for x in 0..1 { a = a; } a",
        "x as Field",
        "x / 1",
        "let mut a = x; for _ in 0..4097 { a = a; } a",
        "x; x",
        "x // }",
    ] {
        with_source(&format!("{header} {{ {body} }}"), |s| {
            reject(source(file, s, None))
        });
    }
    with_source(
        &format!("{array} {{ let mut a=x[0]; for i in 0..2 {{ a=x[i]; }} a }}"),
        |s| reject(source(file, s, None)),
    );
    let deep = format!("{header} {{ {}x{} }}", "(".repeat(200), ")".repeat(200));
    with_source(&deep, |s| reject(source(file, s, None)));
}

#[test]
fn source_checks_the_zero_mask_and_rejects_an_omitted_bit_after_rebinding() {
    let a = "examples/certificates/zero_mask.json";
    let s = "examples/certificates/zero_mask/reference.nr";
    let mut p = checked_source(a, s);
    let r = success(source(a, s, Some(&p)));
    assert_eq!(r["diagram_checks"], 1);
    assert!(r["diagram_nodes"].as_u64().unwrap() > 0);
    assert_eq!(r["statement"]["outputs"], json!([10]));
    let text = std::fs::read_to_string(s).unwrap();
    // With only b[7] set and x=3, y=5 this changes 25 to 9.
    let omitted = text.replace("b[7]", "b[6]");
    with_source(&omitted, |bad| {
        p["statement"]["source_sha256"] = json!(digest(bad));
        for proof in [None, Some(&p)] {
            let out = source(a, bad, proof);
            assert!(
                String::from_utf8_lossy(&out.stderr).contains("source identity unproved for w10")
            );
            reject(out);
        }
    });
    let gram = "examples/certificates/gram2.json";
    let formula = "examples/certificates/gram2/reference.nr";
    let plain = checked_source(gram, formula);
    let receipt = success(source(gram, formula, Some(&plain)));
    assert_eq!(receipt["diagram_checks"], 0);
    assert_eq!(receipt["diagram_nodes"], 0);
}
