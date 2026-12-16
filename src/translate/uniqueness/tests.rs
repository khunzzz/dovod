use acir::circuit::{Circuit, PublicInputs, opcodes::BlackBoxFuncCall, opcodes::FunctionInput};
use acir::native_types::Witness;

use super::*;

fn range(witness: u32, num_bits: u32) -> Opcode<FieldElement> {
    Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
        input: FunctionInput::Witness(Witness(witness)),
        num_bits,
    })
}

fn inputs(circuit: &Circuit<FieldElement>) -> BTreeSet<usize> {
    let mut set = BTreeSet::from([0]);
    set.extend(circuit.public_parameters.0.iter().map(|w| signal_for(*w)));
    set
}

// `w8 = w0 - 256*w7` with `w7 < 2^24` and `w8 < 2^8`: division with
// remainder by 256, the shape every Noir integer division compiles to.
#[test]
fn euclidean_split_determines_quotient_and_remainder() {
    let mut split = Expression::default();
    split.push_addition_term(FieldElement::one(), Witness(8));
    split.push_addition_term(-FieldElement::one(), Witness(0));
    split.push_addition_term(FieldElement::from(256u32), Witness(7));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0)].into_iter().collect()),
        opcodes: vec![range(7, 24), range(8, 8), Opcode::AssertZero(split)],
        ..Circuit::<FieldElement>::default()
    };

    let uniqueness = infer_uniqueness(&circuit, &inputs(&circuit));
    assert!(uniqueness.determined.contains(&signal_for(Witness(7))));
    assert!(uniqueness.determined.contains(&signal_for(Witness(8))));
}

// Division by a constant that is not a power of two, exactly as Noir
// compiles `t / 86400` and `t % 86400` when it parses a date:
//   ASSERT w141 = w1 - 86400*w140      (split)
//   RANGE  w140, 48                    (quotient width)
//   ASSERT w142 = w141 + 44672
//   RANGE  w142, 17                    (so w141 < 2^17 - 44672 = 86400)
// The remainder is strictly below the divisor and nothing wraps, so both
// halves are determined.
#[test]
fn euclidean_split_with_a_non_power_of_two_divisor() {
    let mut split = Expression::default();
    split.push_addition_term(FieldElement::one(), Witness(141));
    split.push_addition_term(-FieldElement::one(), Witness(1));
    split.push_addition_term(FieldElement::from(86400u32), Witness(140));
    let mut slack = Expression::default();
    slack.push_addition_term(FieldElement::one(), Witness(142));
    slack.push_addition_term(-FieldElement::one(), Witness(141));
    slack.q_c = -FieldElement::from(44672u32);

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(1)].into_iter().collect()),
        opcodes: vec![
            range(140, 48),
            range(141, 17),
            Opcode::AssertZero(slack),
            range(142, 17),
            Opcode::AssertZero(split),
        ],
        ..Circuit::<FieldElement>::default()
    };

    let uniqueness = infer_uniqueness(&circuit, &inputs(&circuit));
    assert!(uniqueness.determined.contains(&signal_for(Witness(140))));
    assert!(uniqueness.determined.contains(&signal_for(Witness(141))));
}

// The same split with the remainder allowed to reach the divisor itself
// (`R <= 86400` instead of `R < 86400`) has two solutions — `(Q, 86400)`
// and `(Q + 1, 0)` — so neither wire may be claimed.
#[test]
fn euclidean_split_rejects_a_remainder_bound_reaching_the_divisor() {
    let mut split = Expression::default();
    split.push_addition_term(FieldElement::one(), Witness(141));
    split.push_addition_term(-FieldElement::one(), Witness(1));
    split.push_addition_term(FieldElement::from(86400u32), Witness(140));
    let mut slack = Expression::default();
    slack.push_addition_term(FieldElement::one(), Witness(142));
    slack.push_addition_term(-FieldElement::one(), Witness(141));
    slack.q_c = -FieldElement::from(44671u32);

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(1)].into_iter().collect()),
        opcodes: vec![
            range(140, 48),
            range(141, 17),
            Opcode::AssertZero(slack),
            range(142, 17),
            Opcode::AssertZero(split),
        ],
        ..Circuit::<FieldElement>::default()
    };

    let uniqueness = infer_uniqueness(&circuit, &inputs(&circuit));
    assert!(!uniqueness.determined.contains(&signal_for(Witness(140))));
    assert!(!uniqueness.determined.contains(&signal_for(Witness(141))));
}

// Without the range bounds the same equation has a free parameter, so
// neither wire may be claimed.
#[test]
fn euclidean_split_needs_the_range_bounds() {
    let mut split = Expression::default();
    split.push_addition_term(FieldElement::one(), Witness(8));
    split.push_addition_term(-FieldElement::one(), Witness(0));
    split.push_addition_term(FieldElement::from(256u32), Witness(7));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0)].into_iter().collect()),
        opcodes: vec![Opcode::AssertZero(split)],
        ..Circuit::<FieldElement>::default()
    };

    let uniqueness = infer_uniqueness(&circuit, &inputs(&circuit));
    assert!(!uniqueness.determined.contains(&signal_for(Witness(7))));
    assert!(!uniqueness.determined.contains(&signal_for(Witness(8))));
}

// `slack = limit - value` with a range check on `slack` bounds `value` by
// `limit`, which is tighter than any bit width. Noir bounds the quotient of
// a `Field as uN` cast exactly this way.
#[test]
fn a_slack_variable_tightens_the_bound_below_the_bit_width() {
    // w1 + w0 - 1000 = 0, both range-checked to 16 bits.
    let mut slack = Expression::default();
    slack.push_addition_term(FieldElement::one(), Witness(1));
    slack.push_addition_term(FieldElement::one(), Witness(0));
    slack.q_c = -FieldElement::from(1000u32);

    let circuit = Circuit {
        opcodes: vec![range(0, 16), range(1, 16), Opcode::AssertZero(slack)],
        ..Circuit::<FieldElement>::default()
    };

    let uniqueness = infer_uniqueness(&circuit, &BTreeSet::from([0]));
    assert_eq!(
        uniqueness.bound(signal_for(Witness(0))),
        Some(&BigUint::from(1000u32)),
        "the range check gives 2^16 - 1; the slack variable gives 1000"
    );
}

// The IsZero gadget: `w2 = 1 - w0*w1` and `w0*w2 = 0` determine `w2` by a
// case split on `w0`, while the inverse hint `w1` stays free at `w0 = 0`.
#[test]
fn is_zero_gadget_determines_the_flag_but_not_the_hint() {
    let mut flag = Expression::default();
    flag.push_multiplication_term(-FieldElement::one(), Witness(0), Witness(1));
    flag.push_addition_term(-FieldElement::one(), Witness(2));
    flag.q_c = FieldElement::one();

    let mut guard = Expression::default();
    guard.push_multiplication_term(FieldElement::one(), Witness(0), Witness(2));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0)].into_iter().collect()),
        opcodes: vec![Opcode::AssertZero(flag), Opcode::AssertZero(guard)],
        ..Circuit::<FieldElement>::default()
    };

    let uniqueness = infer_uniqueness(&circuit, &inputs(&circuit));
    assert!(
        uniqueness.determined.contains(&signal_for(Witness(2))),
        "the IsZero flag is a function of its input"
    );
    assert!(
        !uniqueness.determined.contains(&signal_for(Witness(1))),
        "the inverse hint is genuinely free when the input is zero"
    );
}

// `a * b = 1` proves both factors non-zero, which is what lets a later
// constraint be divided by `a`.
#[test]
fn inverse_constraint_proves_both_factors_nonzero() {
    let mut inverse = Expression::default();
    inverse.push_multiplication_term(FieldElement::one(), Witness(0), Witness(1));
    inverse.q_c = -FieldElement::one();

    // w2 * w0 = w3, with w3 public: solvable for w2 only because w0 != 0.
    let mut divide = Expression::default();
    divide.push_multiplication_term(FieldElement::one(), Witness(0), Witness(2));
    divide.push_addition_term(-FieldElement::one(), Witness(3));

    let circuit = Circuit {
        public_parameters: PublicInputs([Witness(0), Witness(3)].into_iter().collect()),
        opcodes: vec![Opcode::AssertZero(inverse), Opcode::AssertZero(divide)],
        ..Circuit::<FieldElement>::default()
    };

    let uniqueness = infer_uniqueness(&circuit, &inputs(&circuit));
    assert!(uniqueness.determined.contains(&signal_for(Witness(1))));
    assert!(uniqueness.determined.contains(&signal_for(Witness(2))));
}
