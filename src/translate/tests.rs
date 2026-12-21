//! Shape-level unit tests: assert the kind, wires and coefficients of the IR
//! emitted for each supported opcode, plus the fixed-known and
//! unsupported-opcode scope queries.

use crate::model::Constraint;
use acir::{
    AcirField, FieldElement,
    circuit::{
        Circuit, Opcode, PublicInputs,
        opcodes::{AcirFunctionId, BlackBoxFuncCall, BlockId, BlockType, FunctionInput, MemOp},
    },
    native_types::{Expression, Witness},
};
use num_bigint::BigUint;

use super::{FixedMode, ModelOptions, build_model, expr::expression_to_ir, signal_for};

// A genuinely unsupported opcode (a call to a separate ACIR circuit), used
// to exercise the unsupported-opcode tracking now that deterministic black
// boxes are abstracted rather than blocked.
fn unsupported_call_opcode(input: Witness) -> Opcode<FieldElement> {
    Opcode::Call {
        id: AcirFunctionId::new(0),
        inputs: vec![input],
        outputs: vec![Witness(50)],
        predicate: Expression::default(),
    }
}

#[test]
fn linear_assert_zero_encodes_constant_on_synthetic_wire() {
    let mut expression = Expression::default();
    expression.push_addition_term(FieldElement::one(), Witness(1));
    expression.q_c = FieldElement::from(5u32);

    let input_indices = [0].into_iter().collect();
    let constraint = expression_to_ir(&expression, false, &input_indices).unwrap();

    let Constraint::Linear(terms) = constraint else {
        panic!("expected linear constraint");
    };
    assert_eq!(terms.len(), 2);
    assert_eq!(terms[0].coeff, BigUint::from(1u32));
    assert_eq!(terms[0].var, "x2");
    assert_eq!(terms[1].coeff, BigUint::from(5u32));
    assert_eq!(terms[1].var, "x0");
}

#[test]
fn nonlinear_assert_zero_moves_linear_terms_to_rhs() {
    let mut expression = Expression::default();
    expression.push_multiplication_term(FieldElement::one(), Witness(1), Witness(2));
    expression.push_addition_term(-FieldElement::one(), Witness(3));

    let input_indices = [0].into_iter().collect();
    let constraint = expression_to_ir(&expression, false, &input_indices).unwrap();

    let Constraint::NonLinear {
        lhs_terms,
        rhs_terms,
    } = constraint
    else {
        panic!("expected nonlinear constraint");
    };
    assert_eq!(lhs_terms.len(), 1);
    assert_eq!(lhs_terms[0].coeff, BigUint::from(1u32));
    assert_eq!(lhs_terms[0].var_a, "x2");
    assert_eq!(lhs_terms[0].var_b, "x3");
    assert_eq!(rhs_terms.len(), 1);
    assert_eq!(rhs_terms[0].coeff, BigUint::from(1u32));
    assert_eq!(rhs_terms[0].var, "x4");
}

// x=w0, t=w1, u=w2, y=w3. For t²=t and u=x+t we have y=x².
fn quadratic_example() -> Circuit<FieldElement> {
    let (x, t, u, y) = (Witness(0), Witness(1), Witness(2), Witness(3));
    let one = FieldElement::one();
    let mut bit = Expression::default();
    bit.push_multiplication_term(one, t, t);
    bit.push_addition_term(-one, t);
    let mut shift = Expression::default();
    shift.push_addition_term(one, u);
    shift.push_addition_term(-one, x);
    shift.push_addition_term(-one, t);
    let mut out = Expression::default();
    out.push_addition_term(one, y);
    out.push_multiplication_term(-one, u, u);
    out.push_multiplication_term(one + one, x, t);
    out.push_addition_term(one, t);
    Circuit {
        public_parameters: PublicInputs([x].into_iter().collect()),
        return_values: PublicInputs([y].into_iter().collect()),
        opcodes: vec![bit, shift, out]
            .into_iter()
            .map(Opcode::AssertZero)
            .collect(),
        ..Circuit::default()
    }
}

#[test]
fn quadratic_output_identity() {
    let c = quadratic_example();
    let model = build_model(&c, ModelOptions::default());
    assert!(model.is_trivially_determined(Witness(3)));
    assert!(!model.is_trivially_determined(Witness(1)));
    assert!(!model.is_trivially_determined(Witness(2)));
    let results = super::quadratic::prove(
        &c,
        &model.input_indices,
        &[Witness(3), Witness(1), Witness(2)],
    );
    assert_eq!(results.len(), 1);
    assert_eq!(results[&Witness(3)].len(), 5);
}

#[test]
fn quadratic_does_not_assume_boolean_or_free_input() {
    let mut c = quadratic_example();
    let x = signal_for(Witness(0));
    let out = [Witness(3)];
    assert!(super::quadratic::prove(&c, &[0].into(), &out).is_empty());
    c.opcodes.remove(0);
    assert!(!build_model(&c, ModelOptions::default()).is_trivially_determined(out[0]));
    assert!(super::quadratic::prove(&c, &[0, x].into(), &out).is_empty());
}

#[test]
fn quadratic_is_bounded_and_respects_order_and_coefficients() {
    let mut c = quadratic_example();
    c.opcodes.reverse();
    let fixed = [0, signal_for(Witness(0))].into();
    let out = [Witness(3)];
    assert!(super::quadratic::prove(&c, &fixed, &out).contains_key(&out[0]));
    if let Opcode::AssertZero(e) = &mut c.opcodes[0] {
        e.push_addition_term(FieldElement::one(), Witness(1));
    }
    assert!(!build_model(&c, ModelOptions::default()).is_trivially_determined(out[0]));
    assert!(super::quadratic::prove(&c, &fixed, &out).is_empty());
    let mut large = quadratic_example();
    large.opcodes.resize(1024, large.opcodes[0].clone());
    assert!(super::quadratic::prove(&large, &fixed, &out).is_empty());
}

#[test]
fn modular_negation_handles_zero_and_noncanonical_inputs() {
    let p = crate::field::field_modulus();
    for n in [
        BigUint::from(0u8),
        &p - 1u8,
        p.clone(),
        &p + 1u8,
        &p * &p + 3u8,
    ] {
        let neg = super::ir::neg_mod_coeff(&n);
        assert!(neg < p);
        assert_eq!((neg + n) % &p, BigUint::from(0u8));
    }
}

#[test]
fn witness_zero_shifts_to_signal_one() {
    assert_eq!(signal_for(Witness(0)), 1);
}

#[test]
fn model_includes_synthetic_wire_and_shifted_input() {
    let circuit = Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::AllParams,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.n_wires, 2);
    assert!(model.input_indices.contains(&0));
    assert!(model.input_indices.contains(&1));
}

#[test]
fn public_fixed_mode_does_not_fix_private_parameters() {
    let circuit = Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert!(model.input_indices.contains(&0));
    assert!(!model.input_indices.contains(&1));
}

#[test]
fn linear_assertion_marks_target_known_from_public_input() {
    let mut expression = Expression::default();
    expression.push_addition_term(FieldElement::one(), Witness(1));
    expression.push_addition_term(-FieldElement::one(), Witness(0));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0)].into_iter().collect()),
        opcodes: vec![Opcode::AssertZero(expression)],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert!(!model.input_indices.contains(&signal_for(Witness(1))));
    assert!(model.is_fixed_known_signal(signal_for(Witness(1))));
}

#[test]
fn linear_knownness_propagates_through_supported_chain() {
    let mut first = Expression::default();
    first.push_addition_term(FieldElement::one(), Witness(1));
    first.push_addition_term(-FieldElement::one(), Witness(0));

    let mut second = Expression::default();
    second.push_addition_term(FieldElement::one(), Witness(2));
    second.push_addition_term(-FieldElement::from(3u32), Witness(1));
    second.q_c = -FieldElement::from(5u32);

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0)].into_iter().collect()),
        opcodes: vec![Opcode::AssertZero(first), Opcode::AssertZero(second)],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert!(model.is_fixed_known_signal(signal_for(Witness(1))));
    assert!(model.is_fixed_known_signal(signal_for(Witness(2))));
}

#[test]
fn nonlinear_assertion_does_not_mark_target_known() {
    let mut expression = Expression::default();
    expression.push_multiplication_term(FieldElement::one(), Witness(1), Witness(1));
    expression.push_addition_term(-FieldElement::one(), Witness(0));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0)].into_iter().collect()),
        opcodes: vec![Opcode::AssertZero(expression)],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert!(!model.is_fixed_known_signal(signal_for(Witness(1))));
}

#[test]
fn target_constraints_keep_the_chain_that_feeds_the_target() {
    let mut first = Expression::default();
    first.push_addition_term(FieldElement::one(), Witness(1));
    first.push_addition_term(-FieldElement::one(), Witness(0));

    let mut second = Expression::default();
    second.push_addition_term(FieldElement::one(), Witness(2));
    second.push_addition_term(-FieldElement::one(), Witness(1));

    let mut boundary = Expression::default();
    boundary.push_multiplication_term(FieldElement::one(), Witness(4), Witness(3));
    boundary.push_multiplication_term(-FieldElement::one(), Witness(4), Witness(2));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0)].into_iter().collect()),
        opcodes: vec![
            Opcode::AssertZero(first),
            Opcode::AssertZero(second),
            Opcode::AssertZero(boundary),
        ],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );
    let (orig, alt) = model.target_constraints(Witness(3));

    // The chain `w1 = w0`, `w2 = w1` reaches the target through `w4*(w3 - w2)`,
    // so all three constraints stay. Cutting the chain at the fixed-known `w2`
    // would leave `w2` free and make the target look under-constrained.
    assert_eq!(model.orig_constraints.len(), 3);
    assert_eq!(orig.len(), 3);
    assert_eq!(alt.len(), 3);
}

// Regression for the `verified_division_hint` shape, which every Field division
// compiles to: an inverse hint proves the denominator non-zero in a constraint
// that does not otherwise touch the target. Slicing that constraint away lets
// the solver pick `denominator = 0`, making the quotient look free.
#[test]
fn target_constraints_keep_the_non_zero_proof_of_a_divisor() {
    // w1 * w4 = 1  (denominator w1 times its inverse hint w4)
    let mut inverse = Expression::default();
    inverse.push_multiplication_term(FieldElement::one(), Witness(1), Witness(4));
    inverse.q_c = -FieldElement::one();

    // w0 = w1 * w3  (numerator == denominator * quotient hint)
    let mut division = Expression::default();
    division.push_multiplication_term(FieldElement::one(), Witness(1), Witness(3));
    division.push_addition_term(-FieldElement::one(), Witness(0));

    // w3 = w2  (the quotient is returned)
    let mut returned = Expression::default();
    returned.push_addition_term(FieldElement::one(), Witness(3));
    returned.push_addition_term(-FieldElement::one(), Witness(2));

    let circuit = Circuit {
        private_parameters: [Witness(0), Witness(1)].into_iter().collect(),
        return_values: PublicInputs([Witness(2)].into_iter().collect()),
        opcodes: vec![
            Opcode::AssertZero(inverse),
            Opcode::AssertZero(division),
            Opcode::AssertZero(returned),
        ],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::AllParams,
            ..ModelOptions::default()
        },
    );
    let (orig, _alt) = model.target_constraints(Witness(2));

    assert_eq!(
        orig.len(),
        3,
        "the non-zero proof of the divisor was sliced away"
    );
}

#[test]
fn target_constraints_keep_range_auxiliary_group() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
            input: FunctionInput::Witness(Witness(1)),
            num_bits: 3,
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );
    let (orig, alt) = model.target_constraints(Witness(1));

    assert_eq!(orig.len(), 4);
    assert_eq!(alt.len(), 4);
}

#[test]
fn range_allocates_bit_decomposition_constraints() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
            input: FunctionInput::Witness(Witness(0)),
            num_bits: 3,
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.n_wires, 5);
    assert!(model.unsupported_reasons.is_empty());
    assert_eq!(model.orig_constraints.len(), 4);
    assert_eq!(model.alt_constraints.len(), 4);

    for (index, constraint) in model.orig_constraints.iter().take(3).enumerate() {
        let Constraint::NonLinear {
            lhs_terms,
            rhs_terms,
        } = constraint
        else {
            panic!("expected boolean constraint");
        };
        let bit_var = format!("x{}", index + 2);
        assert_eq!(lhs_terms[0].var_a, bit_var);
        assert_eq!(lhs_terms[0].var_b, bit_var);
        assert_eq!(rhs_terms[0].var, bit_var);
    }

    let Constraint::Linear(terms) = &model.orig_constraints[3] else {
        panic!("expected range sum constraint");
    };
    let modulus = crate::field::field_modulus();
    assert_eq!(terms.len(), 4);
    assert_eq!(terms[0].coeff, BigUint::from(1u32));
    assert_eq!(terms[0].var, "x1");
    assert_eq!(terms[1].coeff, &modulus - BigUint::from(1u32));
    assert_eq!(terms[1].var, "x2");
    assert_eq!(terms[2].coeff, &modulus - BigUint::from(2u32));
    assert_eq!(terms[2].var, "x3");
    assert_eq!(terms[3].coeff, &modulus - BigUint::from(4u32));
    assert_eq!(terms[3].var, "x4");
}

#[test]
fn range_zero_constrains_witness_to_zero() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
            input: FunctionInput::Witness(Witness(0)),
            num_bits: 0,
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.n_wires, 2);
    assert!(model.unsupported_reasons.is_empty());
    assert_eq!(model.orig_constraints.len(), 1);

    let Constraint::Linear(terms) = &model.orig_constraints[0] else {
        panic!("expected zero constraint");
    };
    assert_eq!(terms.len(), 1);
    assert_eq!(terms[0].coeff, BigUint::from(1u32));
    assert_eq!(terms[0].var, "x1");
}

#[test]
fn memory_read_with_dynamic_index_is_supported() {
    let block_id = BlockId::new(0);
    let mut read_matches_public = Expression::default();
    read_matches_public.push_addition_term(FieldElement::one(), Witness(4));
    read_matches_public.push_addition_term(-FieldElement::one(), Witness(0));

    let mut return_matches_brillig = Expression::default();
    return_matches_brillig.push_addition_term(FieldElement::one(), Witness(2));
    return_matches_brillig.push_addition_term(-FieldElement::one(), Witness(3));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0), Witness(1)].into_iter().collect()),
        return_values: PublicInputs([Witness(2)].into_iter().collect()),
        opcodes: vec![
            Opcode::MemoryInit {
                block_id,
                init: vec![Witness(3), Witness(0), Witness(0), Witness(0)],
                block_type: BlockType::Memory,
            },
            Opcode::MemoryOp {
                block_id,
                op: MemOp::read_at_mem_index(Witness(1), Witness(4)),
            },
            Opcode::AssertZero(read_matches_public),
            Opcode::AssertZero(return_matches_brillig),
        ],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );
    let (orig, alt) = model.target_constraints(Witness(2));

    assert!(model.unsupported_reasons.is_empty());
    assert_eq!(model.n_wires, 10);
    assert_eq!(model.orig_constraints.len(), 9);
    assert_eq!(orig.len(), 9);
    assert_eq!(alt.len(), 9);
}

#[test]
fn memory_write_updates_state_for_later_reads() {
    let block_id = BlockId::new(0);
    let circuit = Circuit {
        opcodes: vec![
            Opcode::MemoryInit {
                block_id,
                init: vec![Witness(0), Witness(1)],
                block_type: BlockType::Memory,
            },
            Opcode::MemoryOp {
                block_id,
                op: MemOp::write_to_mem_index(Witness(2), Witness(3)),
            },
            Opcode::MemoryOp {
                block_id,
                op: MemOp::read_at_mem_index(Witness(2), Witness(4)),
            },
        ],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert!(model.unsupported_reasons.is_empty());
    assert_eq!(model.n_wires, 12);
    assert_eq!(model.orig_constraints.len(), 11);
    assert_eq!(model.alt_constraints.len(), 11);
}

#[test]
fn range_at_field_width_is_noop() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
            input: FunctionInput::Witness(Witness(0)),
            num_bits: FieldElement::max_num_bits(),
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.n_wires, 2);
    assert!(model.unsupported_reasons.is_empty());
    assert!(model.orig_constraints.is_empty());
    assert!(model.alt_constraints.is_empty());
}

#[test]
fn out_of_range_constant_is_unsupported() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
            input: FunctionInput::Constant(FieldElement::from(4u32)),
            num_bits: 2,
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.unsupported_reasons.len(), 1);
    assert!(model.unsupported_reasons[0].contains("RANGE(2) constant input does not fit"));
}

#[test]
fn bitwise_and_allocates_bit_decomposition_constraints() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::AND {
            lhs: FunctionInput::Witness(Witness(0)),
            rhs: FunctionInput::Witness(Witness(1)),
            num_bits: 2,
            output: Witness(2),
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.n_wires, 10);
    assert!(model.unsupported_reasons.is_empty());
    assert_eq!(model.orig_constraints.len(), 11);
    assert_eq!(model.alt_constraints.len(), 11);

    let Constraint::NonLinear {
        lhs_terms,
        rhs_terms,
    } = &model.orig_constraints[9]
    else {
        panic!("expected first AND bit constraint");
    };
    assert_eq!(lhs_terms[0].coeff, BigUint::from(1u32));
    assert_eq!(lhs_terms[0].var_a, "x4");
    assert_eq!(lhs_terms[0].var_b, "x6");
    assert_eq!(rhs_terms[0].coeff, BigUint::from(1u32));
    assert_eq!(rhs_terms[0].var, "x8");

    let Constraint::NonLinear {
        lhs_terms,
        rhs_terms,
    } = &model.orig_constraints[10]
    else {
        panic!("expected second AND bit constraint");
    };
    assert_eq!(lhs_terms[0].var_a, "x5");
    assert_eq!(lhs_terms[0].var_b, "x7");
    assert_eq!(rhs_terms[0].var, "x9");
}

#[test]
fn bitwise_xor_with_constant_uses_linear_bit_relations() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::XOR {
            lhs: FunctionInput::Witness(Witness(0)),
            rhs: FunctionInput::Constant(FieldElement::from(1u32)),
            num_bits: 2,
            output: Witness(1),
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.n_wires, 7);
    assert!(model.unsupported_reasons.is_empty());
    assert_eq!(model.orig_constraints.len(), 8);
    assert_eq!(model.alt_constraints.len(), 8);

    let modulus = crate::field::field_modulus();
    let Constraint::Linear(terms) = &model.orig_constraints[6] else {
        panic!("expected first XOR bit relation");
    };
    assert_eq!(terms.len(), 3);
    assert_eq!(terms[0].coeff, BigUint::from(1u32));
    assert_eq!(terms[0].var, "x5");
    assert_eq!(terms[1].coeff, BigUint::from(1u32));
    assert_eq!(terms[1].var, "x3");
    assert_eq!(terms[2].coeff, &modulus - BigUint::from(1u32));
    assert_eq!(terms[2].var, "x0");

    let Constraint::Linear(terms) = &model.orig_constraints[7] else {
        panic!("expected second XOR bit relation");
    };
    assert_eq!(terms.len(), 2);
    assert_eq!(terms[0].coeff, BigUint::from(1u32));
    assert_eq!(terms[0].var, "x6");
    assert_eq!(terms[1].coeff, &modulus - BigUint::from(1u32));
    assert_eq!(terms[1].var, "x4");
}

#[test]
fn bitwise_width_at_field_width_is_unsupported() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::AND {
            lhs: FunctionInput::Witness(Witness(0)),
            rhs: FunctionInput::Witness(Witness(1)),
            num_bits: FieldElement::max_num_bits(),
            output: Witness(2),
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.unsupported_reasons.len(), 1);
    assert!(model.unsupported_reasons[0].contains("unsupported AND width"));
}

#[test]
fn bitwise_out_of_range_constant_is_unsupported() {
    let circuit = Circuit {
        opcodes: vec![Opcode::BlackBoxFuncCall(BlackBoxFuncCall::XOR {
            lhs: FunctionInput::Witness(Witness(0)),
            rhs: FunctionInput::Constant(FieldElement::from(4u32)),
            num_bits: 2,
            output: Witness(1),
        })],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::Public,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.unsupported_reasons.len(), 1);
    assert!(model.unsupported_reasons[0].contains("RANGE(2) constant input does not fit"));
}

#[test]
fn unrelated_unsupported_opcode_does_not_block_target() {
    let circuit = Circuit {
        opcodes: vec![unsupported_call_opcode(Witness(9))],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::AllParams,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.unsupported_reasons.len(), 1);
    assert!(model.unsupported_for_target(Witness(1)).is_empty());
}

#[test]
fn related_unsupported_opcode_is_tracked_for_relaxation() {
    let mut expression = Expression::default();
    expression.push_addition_term(FieldElement::one(), Witness(1));
    expression.push_addition_term(-FieldElement::one(), Witness(9));

    let circuit = Circuit {
        opcodes: vec![
            Opcode::AssertZero(expression),
            unsupported_call_opcode(Witness(9)),
        ],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::AllParams,
            ..ModelOptions::default()
        },
    );

    assert_eq!(model.unsupported_for_target(Witness(1)).len(), 1);
}

#[test]
fn unsupported_opcode_sharing_only_fixed_input_does_not_block_target() {
    let mut expression = Expression::default();
    expression.push_addition_term(FieldElement::one(), Witness(1));
    expression.push_addition_term(-FieldElement::one(), Witness(0));

    let circuit = Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        opcodes: vec![
            Opcode::AssertZero(expression),
            unsupported_call_opcode(Witness(0)),
        ],
        ..Circuit::<FieldElement>::default()
    };

    let model = build_model(
        &circuit,
        ModelOptions {
            fixed_mode: FixedMode::AllParams,
            ..ModelOptions::default()
        },
    );

    assert!(model.unsupported_for_target(Witness(1)).is_empty());
}

// The indexed local window must be exactly the window the original full
// rescan produced: same wires, same groups, same order, same pins. The rescan
// is kept here verbatim as the reference and compared on every witness of
// every example circuit, at the radii refinement uses and one beyond.
#[test]
fn indexed_local_window_matches_the_full_rescan() {
    use std::collections::BTreeSet;

    fn reference(
        model: &super::AcirModel,
        target: Witness,
        radius: usize,
    ) -> (Vec<Constraint>, Vec<Constraint>) {
        let signal = super::signal_for(target);
        let mut cut = BTreeSet::new();
        cut.insert(0);
        cut.extend(model.constant_signals.keys().copied());
        cut.extend(model.fixed_known_signals.iter().copied());
        cut.remove(&signal);
        let mut window = BTreeSet::from([signal]);
        for _ in 0..radius {
            let mut grown = window.clone();
            for edge in &model.dependency_edges {
                if !edge.iter().any(|wire| window.contains(wire)) {
                    continue;
                }
                for wire in edge {
                    if !cut.contains(wire) {
                        grown.insert(*wire);
                    }
                }
            }
            if grown == window {
                break;
            }
            window = grown;
        }
        let (mut orig, mut alt, mut pinned) = (Vec::new(), Vec::new(), BTreeSet::new());
        for group in model
            .constraint_groups
            .iter()
            .filter(|group| group.wires.iter().any(|wire| window.contains(wire)))
            .chain(&model.global_groups)
        {
            orig.extend(
                model.orig_constraints[group.orig_range.clone()]
                    .iter()
                    .cloned(),
            );
            alt.extend(
                model.alt_constraints[group.alt_range.clone()]
                    .iter()
                    .cloned(),
            );
            for wire in &group.wires {
                if model.constant_signals.contains_key(wire) {
                    pinned.insert(*wire);
                }
            }
        }
        for wire in pinned {
            let value = &model.constant_signals[&wire];
            orig.push(Constraint::VarEq(format!("x{wire}"), value.clone()));
            if !model.input_indices.contains(&wire) {
                alt.push(Constraint::VarEq(format!("y{wire}"), value.clone()));
            }
        }
        (orig, alt)
    }

    let examples = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("examples/artifacts");
    let mut compared = 0;
    for entry in std::fs::read_dir(examples).unwrap() {
        let path = entry.unwrap().path();
        let loaded = crate::artifact::load_programs(&path).unwrap();
        for program in &loaded.programs {
            for circuit in &program.program.functions {
                for fixed_mode in [FixedMode::Public, FixedMode::AllParams] {
                    let model = build_model(
                        circuit,
                        ModelOptions {
                            fixed_mode,
                            ..ModelOptions::default()
                        },
                    );
                    for index in 0..(model.witness_wire_limit as u32).saturating_sub(1) {
                        for radius in [1, 2, 3] {
                            let indexed = model.local_window(Witness(index), radius);
                            let (orig, alt) = reference(&model, Witness(index), radius);
                            assert_eq!(
                                format!("{:?}", indexed.orig),
                                format!("{orig:?}"),
                                "{} w{index} radius {radius}",
                                path.display()
                            );
                            assert_eq!(format!("{:?}", indexed.alt), format!("{alt:?}"));
                            compared += 1;
                        }
                    }
                }
            }
        }
    }
    assert!(compared > 20, "compared only {compared} windows");
}

#[test]
fn omission_scope_matches_connectivity_cut_at_fixed_inputs() {
    let mut ops = vec![unsupported_call_opcode(Witness(7))];
    for i in (1..9).rev() {
        let mut e = Expression::default();
        e.push_addition_term(FieldElement::one(), Witness(i - 1));
        e.push_addition_term(-FieldElement::one(), Witness(i));
        ops.push(Opcode::AssertZero(e));
    }
    ops.push(Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
        input: FunctionInput::Constant(FieldElement::from(8u32)),
        num_bits: 2,
    }));
    for cut in 0..9 {
        let c = Circuit {
            private_parameters: [Witness(cut)].into_iter().collect(),
            opcodes: ops.clone(),
            ..Default::default()
        };
        let m = build_model(
            &c,
            ModelOptions {
                fixed_mode: FixedMode::AllParams,
                ..Default::default()
            },
        );
        for i in 0..=10 {
            let expected = if i == cut {
                vec![]
            } else if (i < cut && 7 < cut) || (i > cut && 7 > cut && i <= 8) {
                vec![0, 9]
            } else {
                vec![9]
            };
            let ids = m
                .unsupported_for_target(Witness(i))
                .into_iter()
                .map(|issue| issue.index)
                .collect::<Vec<_>>();
            assert_eq!(ids, expected, "cut={cut} target={i}");
        }
    }
}

#[test]
fn report_memory_matches_full_components_counts_and_errors() {
    let block_id = BlockId::new(0);
    let init = |init| Opcode::MemoryInit {
        block_id,
        init,
        block_type: BlockType::Memory,
    };
    let access = |i, write| Opcode::MemoryOp {
        block_id,
        op: if write {
            MemOp::write_to_mem_index(Witness(0), Witness(i))
        } else {
            MemOp::read_at_mem_index(Witness(0), Witness(i))
        },
    };
    for fixed_mode in [FixedMode::Public, FixedMode::AllParams] {
        for mask in 0..8 {
            let circuit = Circuit {
                public_parameters: PublicInputs([Witness(0)].into()),
                private_parameters: [Witness(1)].into(),
                opcodes: vec![
                    init(vec![]),
                    access(10, false),
                    access(11, true),
                    init(vec![Witness(0), Witness(1), Witness(1)]),
                    unsupported_call_opcode(Witness(2)),
                    access(2, mask & 1 != 0),
                    access(3, mask & 2 != 0),
                    access(4, mask & 4 != 0),
                    Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                        input: FunctionInput::Witness(Witness(3)),
                        num_bits: 64,
                    }),
                    init(vec![Witness(5)]),
                    access(6, false),
                    access(7, true),
                    access(8, false),
                ],
                ..Circuit::<FieldElement>::default()
            };
            let options = ModelOptions {
                fixed_mode,
                ..Default::default()
            };
            let full = build_model(&circuit, options);
            let short = super::build_scan_model(&circuit, options, &Default::default(), true);
            assert_eq!(full.n_wires, short.n_wires);
            assert_eq!(
                full.orig_constraints.len(),
                short.orig_constraints.len() + short.report_memory_constraints
            );
            assert_eq!(
                full.alt_constraints.len(),
                short.alt_constraints.len() + short.report_memory_constraints
            );
            assert_eq!(full.fixed_known_signals, short.fixed_known_signals);
            assert_eq!(full.constant_signals, short.constant_signals);
            assert_eq!(full.unsupported_reasons, short.unsupported_reasons);
            assert_eq!(full.abstracted_reasons, short.abstracted_reasons);
            let signals = (0..12).map(|w| signal_for(Witness(w))).collect::<Vec<_>>();
            assert_eq!(
                full.abstraction_groups(&signals),
                short.abstraction_groups(&signals)
            );
            for i in 0..12 {
                let issues = |m: &super::AcirModel| {
                    m.unsupported_for_target(Witness(i))
                        .iter()
                        .map(|u| u.index)
                        .collect::<Vec<_>>()
                };
                assert_eq!(issues(&full), issues(&short), "{fixed_mode:?} {mask} w{i}");
            }
            // Shared initial cells cannot link two independent reads.
            if mask == 0 {
                assert_eq!(
                    short.unsupported_for_target(Witness(3)).is_empty(),
                    matches!(fixed_mode, FixedMode::AllParams)
                );
            }
            assert!(short.unsupported_for_target(Witness(8)).is_empty());
        }
    }
}

#[test]
#[should_panic(expected = "report-only memory has no solver query")]
fn report_memory_cannot_be_submitted_to_a_solver() {
    let block_id = BlockId::new(0);
    let c = Circuit {
        opcodes: vec![
            Opcode::MemoryInit {
                block_id,
                init: vec![Witness(0)],
                block_type: BlockType::Memory,
            },
            Opcode::MemoryOp {
                block_id,
                op: MemOp::read_at_mem_index(Witness(1), Witness(2)),
            },
        ],
        ..Circuit::<FieldElement>::default()
    };
    let m = super::build_scan_model(&c, ModelOptions::default(), &Default::default(), true);
    let _ = m.query(Witness(2), m.target_constraints_at(Witness(2), 0));
}
