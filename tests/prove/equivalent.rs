use super::*;

const CUBIC: &str = "examples/certificates/cubic.json";
const EXPANDED: &str = "examples/certificates/cubic_expanded.json";
const CHOOSE: &str = "examples/certificates/choose.json";
const SQUARE: &str = "examples/certificates/select_square.json";
const ID: &str = "examples/certificates/identity.json";

fn eq(a: &str, b: &str, opts: &[&str], proof: Option<&Value>) -> Output {
    let mut args = vec![b];
    args.extend_from_slice(opts);
    function_proof("equivalent", a, &args, proof)
}

fn pair(a: &str, b: &str, opts: &[&str]) -> (Value, Value) {
    let p = success(eq(a, b, opts, None));
    let r = success(eq(a, b, opts, Some(&p)));
    assert_eq!(r["statement"], p["statement"]);
    assert_eq!(r["status"], "verified");
    assert_eq!(r["property"], "total_output_equivalence_on_domain");
    assert_eq!(p["statement"]["schema"], "dovod-equivalent-bn254-v1");
    assert_eq!(p["statement"]["fixed"], "all-params");
    (p, r)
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
    copy["statement"]["left"]["artifact_sha256"] = json!(format!("{digest:064x}"));
    copy
}

#[test]
fn equivalence_checks_every_row_and_the_exact_input_domain() {
    let (p, r) = pair(CHOOSE, SQUARE, &[]);
    assert_eq!(r["statement"]["ranges"], json!([[0, 1]]));
    assert_eq!(r["constraint_checks"], json!([5, 3]));
    reject(eq(SQUARE, CHOOSE, &[], Some(&p)));
    let (plain, _) = pair(CUBIC, EXPANDED, &[]);
    let mut changed = load(CUBIC);
    let Opcode::AssertZero(e) = &mut changed.opcodes[1] else {
        unreachable!()
    };
    e.q_c += F::one();
    let mut impossible = load(CUBIC);
    impossible.opcodes.push(Opcode::AssertZero(Expression {
        q_c: F::one(),
        ..Default::default()
    }));
    let mut restricted = load(CUBIC);
    restricted.opcodes.push(range(3, 8));
    for c in [changed, impossible, restricted] {
        with_input(artifact(vec![c]), |f| {
            reject(eq(f, EXPANDED, &[], None));
            reject(eq(f, EXPANDED, &[], Some(&rebind(&plain, f))));
        });
    }
    for bits in [2, 8, 128] {
        let mut a = load(CHOOSE);
        let mut b = load(SQUARE);
        a.opcodes[0] = range(0, bits);
        b.opcodes[0] = range(0, bits);
        with_input(artifact(vec![a]), |f| {
            reject(eq(f, SQUARE, &[], None));
            with_input(artifact(vec![b]), |g| {
                // For b=2,x=1,y=0 the results are 2 and 4.
                reject(eq(f, g, &[], None));
            });
        });
    }
}

#[test]
fn equivalence_replays_invertible_minors_without_trusting_elimination() {
    let f = "examples/certificates/coupled.json";
    let (p, r) = pair(f, ID, &[]);
    assert_eq!(r["free_parameters"], json!([0, 0]));
    let block = &p["left"][0]["solve"];
    assert_eq!(block["rows"].as_array().unwrap().len(), 4);
    for kind in ["rows", "wires"] {
        let mut bad = p.clone();
        bad["left"][0]["solve"][kind][1] = block[kind][0].clone();
        reject(eq(f, ID, &[], Some(&bad)));
    }
    let mut bad = p.clone();
    bad["left"][0]["solve"]["wires"][0] = json!(0);
    reject(eq(f, ID, &[], Some(&bad)));
    let mut bad = p.clone();
    bad["right"] = json!([{"free":1}]);
    reject(eq(f, ID, &[], Some(&bad)));
}

#[test]
fn equivalence_keeps_free_coordinates_independent_even_on_the_same_artifact() {
    // a+b=x, y=a+b. The fiber has p points but a unique return.
    let mut e = Expression::default();
    e.push_addition_term(F::one(), W(2));
    e.push_addition_term(F::one(), W(3));
    let mut row = e.clone();
    row.push_addition_term(-F::one(), W(0));
    e.push_addition_term(-F::one(), W(1));
    let mut c = circuit(vec![Opcode::AssertZero(row), Opcode::AssertZero(e)], &[1]);
    with_input(artifact(vec![c.clone()]), |f| {
        let (p, r) = pair(f, ID, &[]);
        assert_eq!(r["free_parameters"], json!([1, 0]));
        pair(f, f, &[]);
        let mut bad = p.clone();
        bad["left"].as_array_mut().unwrap().remove(0);
        reject(eq(f, ID, &[], Some(&bad)));
    });
    c.return_values = PublicInputs([W(2)].into());
    with_input(artifact(vec![c]), |f| {
        reject(eq(f, f, &[], None));
    });
    with_input(artifact(vec![circuit(vec![], &[1])]), |f| {
        reject(eq(f, f, &[], None));
    });
}

#[test]
fn equivalence_requires_complete_bijections_and_binds_their_order() {
    let mut a = circuit(vec![add(0, 2), add(1, 3)], &[2, 3]);
    a.private_parameters.insert(W(1));
    let mut b = a.clone();
    b.opcodes = vec![add(0, 3), add(1, 2)];
    with_input(artifact(vec![a]), |f| {
        with_input(artifact(vec![b]), |g| {
            reject(eq(f, g, &[], None));
            let inputs = ["--input", "1:0", "--input", "0:1"];
            let outputs = ["--output", "2:3", "--output", "3:2"];
            let (p, _) = pair(f, g, &inputs);
            pair(f, g, &outputs);
            reject(eq(f, g, &outputs, Some(&p)));
            reject(eq(f, g, &["--input", "0:1"], None));
            reject(eq(f, g, &["--output", "2:2", "--output", "3:2"], None));
            reject(eq(f, g, &["--input", "1:1", "--input", "1:0"], None));
        })
    });
    let empty = artifact(vec![circuit(vec![], &[])]);
    with_input(empty, |f| reject(eq(f, f, &[], None)));
}

#[test]
fn equivalence_revisits_early_rows_connected_by_a_later_equation() {
    // a+b=2x, c+d=2x, a+c=2x, b+2d=3x. A single forward pass
    // starting at a+b would miss c+d and incorrectly propose a free wire.
    let mut ops = vec![];
    for (a, b, k) in [(1, 2, 1u32), (3, 4, 1), (1, 3, 1), (2, 4, 2)] {
        let mut row = Expression::default();
        row.push_addition_term(F::one(), W(a));
        row.push_addition_term(F::from(k), W(b));
        row.push_addition_term(-F::from(k + 1), W(0));
        ops.push(Opcode::AssertZero(row));
    }
    for _ in 0..4 {
        with_input(artifact(vec![circuit(ops.clone(), &[1])]), |f| {
            let (_, r) = pair(f, ID, &[]);
            assert_eq!(r["free_parameters"], json!([0, 0]));
        });
        ops.rotate_left(1);
    }
}

fn product(a: u32, b: u32, out: u32) -> Opcode<F> {
    let mut row = Expression::default();
    row.push_multiplication_term(F::one(), W(a), W(b));
    row.push_addition_term(-F::one(), W(out));
    Opcode::AssertZero(row)
}

#[test]
fn equivalence_reduces_repeated_boolean_powers_before_naming_products() {
    // m times m is m over all 2^128 independent input patterns.
    let mut ops: Vec<_> = (0..128).map(|w| range(w, 1)).collect();
    let mut m = 0;
    for w in 1..128 {
        ops.push(product(m, w, 127 + w));
        m = 127 + w;
    }
    let mut a = circuit(ops, &[m]);
    a.private_parameters = (0..128).map(W).collect();
    let mut b = a.clone();
    b.opcodes.push(product(m, m, 255));
    b.return_values = PublicInputs([W(255)].into());
    with_input(artifact(vec![a.clone()]), |f| {
        with_input(artifact(vec![b.clone()]), |g| {
            let (_, receipt) = pair(f, g, &[]);
            assert_eq!(receipt["interned_definitions"], 0);
            assert_eq!(
                receipt["statement"]["ranges"].as_array().unwrap().len(),
                128
            );
        })
    });
    a.opcodes[57] = range(57, 2);
    b.opcodes[57] = range(57, 2);
    with_input(artifact(vec![a]), |f| {
        with_input(artifact(vec![b]), |g| {
            reject(eq(f, g, &[], None));
        })
    });
}

#[test]
fn equivalence_shares_only_identical_high_degree_definitions() {
    let mut a = circuit(vec![add(0, 1)], &[257]);
    for w in 1..=256 {
        a.opcodes.push(product(w, w, w + 1));
    }
    let mut b = a.clone();
    b.opcodes.reverse();
    with_input(artifact(vec![a]), |f| {
        with_input(artifact(vec![b.clone()]), |g| {
            let (proof, receipt) = pair(f, g, &[]);
            assert!(receipt["interned_definitions"].as_u64().unwrap() > 30);
            let mut bad = proof.clone();
            bad["right"].as_array_mut().unwrap().reverse();
            reject(eq(f, g, &[], Some(&bad)));
        });
        let Opcode::AssertZero(e) = b.opcodes.last_mut().unwrap() else {
            unreachable!()
        };
        e.q_c = F::zero();
        with_input(artifact(vec![b]), |g| reject(eq(f, g, &[], None)));
    });
}

#[test]
fn equivalence_opens_only_the_uncancelled_names() {
    // Both sides include x0^(2^256). Opening it would exceed the degree
    // budget. The remaining square spans 33*33 products on the left,
    // compared with three smaller products on the right.
    let sum = |inputs: std::ops::Range<u32>, out: u32| {
        let mut row = Expression::default();
        for x in inputs {
            row.push_addition_term(F::one(), W(x));
        }
        row.push_addition_term(-F::one(), W(out));
        Opcode::AssertZero(row)
    };
    let mut previous = 0;
    let mut ops = vec![];
    for w in 40..296 {
        ops.push(product(previous, previous, w));
        previous = w;
    }
    let mut a = circuit(ops, &[33]);
    a.private_parameters = (0..33).map(W).collect();
    let mut b = a.clone();
    a.opcodes.push(sum(0..33, 34));
    let mut row = Expression::default();
    row.push_addition_term(F::one(), W(previous));
    row.push_addition_term(-F::one(), W(33));
    row.push_multiplication_term(F::one(), W(34), W(34));
    a.opcodes.push(Opcode::AssertZero(row.clone()));
    b.opcodes.push(sum(0..16, 34));
    b.opcodes.push(sum(16..33, 35));
    row.push_multiplication_term(F::from(2u32), W(34), W(35));
    row.push_multiplication_term(F::one(), W(35), W(35));
    b.opcodes.push(Opcode::AssertZero(row));
    with_input(artifact(vec![a]), |f| {
        with_input(artifact(vec![b.clone()]), |g| {
            let (_, receipt) = pair(f, g, &[]);
            assert!(receipt["interned_definitions"].as_u64().unwrap() > 30);
        });
        let Opcode::AssertZero(e) = b.opcodes.last_mut().unwrap() else {
            unreachable!()
        };
        e.mul_terms[1].0 -= F::one();
        with_input(artifact(vec![b]), |g| reject(eq(f, g, &[], None)));
    });
}
