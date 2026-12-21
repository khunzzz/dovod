use super::*;
use acir::circuit::opcodes::{BlackBoxFuncCall as BoxOp, FunctionInput as Arg};

fn outputs<const N: usize>(first: u32) -> Box<[W; N]> {
    Box::new(std::array::from_fn(|i| W(first + i as u32)))
}

#[test]
fn functional_coverage_requires_every_argument_and_replays_legacy_omission() {
    // The call precedes its input definition and only the last lane feeds the return.
    let op = Opcode::BlackBoxFuncCall(BoxOp::Blake3 {
        inputs: vec![
            Arg::Witness(W(0)),
            Arg::Constant(F::one()),
            Arg::Witness(W(1)),
        ],
        outputs: outputs(2),
    });
    let c = circuit(vec![op, add(0, 1), add(33, 34)], &[1, 34]);
    with_input(artifact(vec![c]), |f| {
        let p = success(coverage(f, &[], None));
        assert_eq!(p["statement"]["schema"], "dovod-coverage-bn254-v8");
        assert_eq!(p["steps"], json!([[1], {"functional":0}, [2]]));
        let r = success(coverage(f, &["--witness", "34"], Some(&p)));
        assert_eq!(r["functional_black_boxes"], json!([0]));
        assert_eq!(r["omitted_black_boxes"], json!([]));
        assert_eq!(r["covered"], json!((1..=34).collect::<Vec<_>>()));
        assert_eq!(r["complete"], true);
        let full = checked(f, &[]);
        assert_eq!(full["statement"]["schema"], "dovod-strong-bn254-v9");
        let report = success(scan(f, &["--strong-proofs"]));
        let receipt = success(strong(f, &["--from-scan"], Some(&report)));
        assert_eq!(receipt["functional_black_boxes"], json!([0]));
        for steps in [
            json!([{"functional":0}, [1], [2]]),
            json!([[1], [0], [2]]),
            json!([[1], {"functional":1}, [2]]),
            json!([[1], {"functional":99}, [2]]),
            json!([[1], {"functional":0}, {"functional":0}, [2]]),
        ] {
            let mut forged = p.clone();
            forged["steps"] = steps;
            reject(coverage(f, &[], Some(&forged)));
        }
        let mut old = p;
        old["statement"]["schema"] = json!("dovod-coverage-bn254-v1");
        reject(coverage(f, &[], Some(&old)));
        old["steps"] = json!([[1]]);
        old["covered"] = json!([1]);
        let r = success(coverage(f, &[], Some(&old)));
        assert_eq!(r["omitted_black_boxes"], json!([0]));
        assert!(r.get("functional_black_boxes").is_none());
        reject(coverage(f, &["--witness", "34"], Some(&old)));
    });
}

#[test]
fn functional_chain_wakes_consumers_and_requires_the_second_input_array() {
    let build = |last| {
        let mut state = [Arg::Constant(F::zero()); 8];
        state[7] = Arg::Witness(W(last));
        let ops = vec![
            BoxOp::Sha256Compression {
                inputs: Box::new([Arg::Witness(W(0)); 16]),
                hash_values: Box::new(state),
                outputs: outputs(58),
            },
            BoxOp::Keccakf1600 {
                inputs: Box::new([Arg::Witness(W(32)); 25]),
                outputs: outputs(33),
            },
            BoxOp::Blake2s {
                inputs: vec![Arg::Witness(W(0))],
                outputs: outputs(1),
            },
        ];
        circuit(
            ops.into_iter().map(Opcode::BlackBoxFuncCall).collect(),
            &[65],
        )
    };
    with_input(artifact(vec![build(57)]), |f| {
        let mut p = checked(f, &[]);
        assert_eq!(
            p["steps"],
            json!([{"functional":2},{"functional":1},{"functional":0}])
        );
        with_input(artifact(vec![build(65)]), |other| {
            // Self-dependence: same number of targets and same step indices.
            p["statement"]["artifact_sha256"] = json!(format!(
                "{:064x}",
                num_bigint::BigUint::from_bytes_be(&Sha256::digest(std::fs::read(other).unwrap()))
            ));
            reject(strong(other, &[], Some(&p)));
            reject(strong(other, &[], None));
            let report = success(scan(other, &["--coverage-proofs"]));
            let r = success(coverage(other, &["--from-scan"], Some(&report)));
            assert_eq!(r["functional_black_boxes"], json!([1, 2]));
            assert_eq!(r["omitted_black_boxes"], json!([0]));
            assert_eq!(r["remaining"], json!((58..=65).collect::<Vec<_>>()));
        });
    });
}

#[test]
fn functional_contract_is_never_inferred_from_arity_or_fixed_inputs_alone() {
    let arg = Arg::Witness(W(0));
    let op = Opcode::BlackBoxFuncCall(BoxOp::EmbeddedCurveAdd {
        input1: Box::new([arg; 2]),
        input2: Box::new([arg; 2]),
        predicate: Arg::Constant(F::one()),
        outputs: (W(2), W(3)),
    });
    with_input(artifact(vec![circuit(vec![add(0, 1), op], &[1, 2])]), |f| {
        let mut p = success(coverage(f, &[], None));
        assert_eq!(p["covered"], json!([1]));
        p["statement"]["schema"] = json!("dovod-coverage-bn254-v8");
        p["steps"] = json!([[0],{"functional":1}]);
        p["covered"] = json!([1, 2, 3]);
        reject(coverage(f, &[], Some(&p)));
        reject(strong(f, &[], None));
    });
}

#[test]
fn functional_state_binds_all_four_inputs_and_the_output_arity() {
    for (n, m, last) in [(4, 4, 0), (3, 4, 0), (4, 3, 0), (4, 4, 4)] {
        let mut inputs = vec![Arg::Witness(W(0)); n];
        inputs[n - 1] = Arg::Witness(W(last));
        let op = Opcode::BlackBoxFuncCall(BoxOp::Poseidon2Permutation {
            inputs,
            outputs: (1..=m).map(W).collect(),
        });
        with_input(artifact(vec![circuit(vec![op], &[1])]), |f| {
            if n == 4 && m == 4 && last == 0 {
                let proof = checked(f, &[]);
                assert_eq!(proof["steps"], json!([{"functional":0}]));
            } else {
                reject(strong(f, &[], None));
                reject(coverage(f, &[], None));
            }
        });
    }
}
