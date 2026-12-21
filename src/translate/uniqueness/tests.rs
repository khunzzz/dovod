use acir::circuit::{Circuit, PublicInputs, opcodes::BlackBoxFuncCall, opcodes::FunctionInput};
use acir::native_types::Witness;

use super::*;

#[test]
fn reverse_chain_only_revisits_neighbors() {
    let mut circuit = Circuit::<FieldElement>::default();
    for i in (1..=128).rev() {
        let mut e = Expression::default();
        e.push_multiplication_term(FieldElement::one(), Witness(i - 1), Witness(i - 1));
        e.push_addition_term(-FieldElement::one(), Witness(i));
        circuit.opcodes.push(Opcode::AssertZero(e));
    }
    for _ in 0..2 {
        let result = infer_uniqueness(&circuit, &BTreeSet::from([0, 1]));
        assert_eq!(result.determined.len(), 130);
        assert!(
            result.visits <= 3 * circuit.opcodes.len(),
            "{} visits",
            result.visits
        );
        circuit.opcodes.reverse();
    }
}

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

fn row(terms: &[(i32, u32)]) -> Opcode<FieldElement> {
    let mut e = Expression::default();
    for &(k, w) in terms {
        let a = FieldElement::from(k.unsigned_abs());
        e.push_addition_term(if k < 0 { -a } else { a }, Witness(w));
    }
    Opcode::AssertZero(e)
}

#[test]
fn coupled_chain_then_square_is_determined_in_both_orders() {
    let mut circuit = Circuit::<FieldElement>::default();
    for i in 1..=5000 {
        circuit
            .opcodes
            .push(row(&[(1, 2 * i), (1, 2 * i - 1), (-1, 2 * i - 2)]));
        circuit.opcodes.push(row(&[(1, 2 * i), (-1, 2 * i - 1)]));
    }
    let mut e = Expression::default();
    e.push_multiplication_term(FieldElement::one(), Witness(10000), Witness(10000));
    e.push_addition_term(-FieldElement::one(), Witness(10001));
    circuit.opcodes.push(Opcode::AssertZero(e));
    for _ in 0..2 {
        let result = infer_uniqueness(&circuit, &BTreeSet::from([0, 1]));
        assert_eq!(result.determined.len(), 10003);
        circuit.opcodes.reverse();
    }
}

#[test]
fn singular_component_pins_only_a_coordinate_and_cancellation_is_exact() {
    let circuit = Circuit {
        opcodes: vec![
            row(&[(1, 1), (1, 2), (1, 3)]),
            row(&[(2, 1), (2, 2)]),
            row(&[(1, 4), (1, 5)]),
            row(&[(2, 4), (2, 5)]),
            row(&[(1, 6), (-1, 6), (0, 7)]),
        ],
        ..Circuit::default()
    };
    let result = infer_uniqueness(&circuit, &BTreeSet::from([0]));
    assert_eq!(
        result.determined,
        BTreeSet::from([0, signal_for(Witness(3))])
    );
}
#[test]
fn sparse_sites_are_unique_and_in_opcode_order() {
    let mut square = Expression::default();
    let w = Witness(900_000_000);
    square.push_multiplication_term(FieldElement::one(), w, w);
    let circuit = Circuit {
        opcodes: vec![Opcode::AssertZero(square), range(2, 4), range(w.0, 8)],
        ..Circuit::default()
    };
    let index = OpcodeIndex::new(&circuit);
    assert_eq!(index.sites(signal_for(w)), &[0, 2]);
    assert!(index.sites(0).is_empty());
}

#[test]
fn linear_budget_exhaustion_never_promotes_a_partial_pivot() {
    let circuit = Circuit {
        opcodes: vec![row(&[(1, 1), (1, 2)]), row(&[(1, 1), (-1, 2)])],
        ..Circuit::default()
    };
    let mut state = infer_uniqueness(&Circuit::default(), &BTreeSet::from([0]));
    let mut fuel = 10;
    linear::solve(
        &mut state,
        &circuit,
        &OpcodeIndex::new(&circuit),
        &mut BTreeSet::from([0, 1]),
        &mut fuel,
        &mut RankBudget::new(0),
    );
    assert_eq!(fuel, 0);
    assert_eq!(state.determined, BTreeSet::from([0]));
}

#[test]
fn linear_differences_cancel_only_products_of_determined_wires() {
    let (x, u, v, y) = (Witness(0), Witness(1), Witness(2), Witness(3));
    let one = FieldElement::one();
    for rhs in [x, u] {
        let mut sum = Expression::default();
        sum.push_addition_term(one, u);
        sum.push_addition_term(one, v);
        let mut out = sum.clone();
        out.push_addition_term(-one, y);
        sum.push_multiplication_term(-one, x, rhs);
        let mut circuit = Circuit {
            public_parameters: PublicInputs([x].into()),
            opcodes: vec![Opcode::AssertZero(sum), Opcode::AssertZero(out)],
            ..Circuit::default()
        };
        for _ in 0..2 {
            let r = infer_uniqueness(&circuit, &inputs(&circuit));
            assert_eq!(r.is_determined(signal_for(y)), rhs == x);
            assert!(!r.is_determined(signal_for(u)));
            assert!(!r.is_determined(signal_for(v)));
            circuit.opcodes.reverse();
        }
    }
}

#[test]
fn affine_inverse_needs_every_term_and_a_nonzero_residual() {
    // h * (x - y + 2) = 1. Neither the sum nor its factors are constants.
    let one = FieldElement::one();
    let mut e = Expression {
        q_c: -one,
        ..Default::default()
    };
    e.push_multiplication_term(one, Witness(0), Witness(2));
    e.push_multiplication_term(-one, Witness(2), Witness(1));
    e.push_addition_term(one + one, Witness(2));
    let check = |expr: Expression<FieldElement>, known: &[u32]| {
        let c = Circuit {
            public_parameters: PublicInputs(known.iter().copied().map(Witness).collect()),
            opcodes: vec![Opcode::AssertZero(expr)],
            ..Default::default()
        };
        infer_uniqueness(&c, &inputs(&c))
            .determined
            .contains(&signal_for(Witness(2)))
    };
    assert!(check(e.clone(), &[0, 1]));
    assert!(!check(e.clone(), &[0]));
    let mut zero = e.clone();
    zero.q_c = FieldElement::zero();
    assert!(!check(zero, &[0, 1]));
    let mut square = e.clone();
    square.push_multiplication_term(one, Witness(2), Witness(2));
    assert!(!check(square, &[0, 1]));
    // Set x=0, y=2 and the extra term to 1. Every h now satisfies the row.
    let mut linear = e.clone();
    linear.push_addition_term(one, Witness(3));
    assert!(!check(linear, &[0, 1, 3]));
    e.push_multiplication_term(one, Witness(3), Witness(4));
    assert!(!check(e, &[0, 1, 3, 4]));
}
