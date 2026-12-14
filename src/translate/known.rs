//! Constant propagation: wires *provably equal to a concrete field element*.
//!
//! These are strictly stronger than the merely *determined* wires that
//! `uniqueness` finds. A constant wire can be pinned with `x_s = c`, so its
//! defining constraints may then be sliced away without changing the solution
//! set. Cutting the cone at a merely determined wire keeps only `x_s = y_s`,
//! which lets the solver choose any value for `s` — including values the
//! circuit forbids — and produces spurious `unsafe` verdicts.

use std::collections::BTreeMap;

use acir::{
    FieldElement,
    circuit::{Circuit, Opcode},
    native_types::Expression,
};
use num_bigint::BigUint;
use num_traits::{One, Zero};

use super::ir::{field_modulus, field_to_biguint, picus_wire};

/// Wires whose value is a concrete field element, derived by exact constant
/// folding over `AssertZero`. Wire 0 (the constant-one wire) seeds the fixpoint.
///
/// Only equality-preserving steps are taken: an expression is folded when every
/// wire in it except one linear occurrence already has a constant value, and the
/// remaining wire is then solved for by multiplying with the modular inverse of
/// its coefficient. The result is exact, so pinning these wires with `VarEq`
/// and slicing their defining constraints away preserves the solution set.
pub(super) fn infer_constant_signals(circuit: &Circuit<FieldElement>) -> BTreeMap<usize, BigUint> {
    let modulus = field_modulus();
    let mut constants = BTreeMap::new();
    constants.insert(0usize, BigUint::one());

    let mut changed = true;
    while changed {
        changed = false;
        for opcode in &circuit.opcodes {
            let Opcode::AssertZero(expression) = opcode else {
                continue;
            };
            if let Some((wire, value)) = solve_single_unknown(expression, &constants, &modulus)
                && constants.insert(wire, value).is_none()
            {
                changed = true;
            }
        }
    }

    constants.remove(&0);
    constants
}

/// Solve `expression = 0` for its single non-constant wire, if there is exactly
/// one and it occurs only linearly.
fn solve_single_unknown(
    expression: &Expression<FieldElement>,
    constants: &BTreeMap<usize, BigUint>,
    modulus: &BigUint,
) -> Option<(usize, BigUint)> {
    let mut constant_part = field_to_biguint(expression.q_c);
    let mut unknown: Option<(usize, BigUint)> = None;

    for (coefficient, lhs, rhs) in &expression.mul_terms {
        let coeff = field_to_biguint(*coefficient);
        if coeff.is_zero() {
            continue;
        }
        // A product contributes a constant only when both operands are known.
        // Anything else leaves a nonlinear unknown, which this pass never
        // attempts to solve.
        let lhs_value = constants.get(&picus_wire(*lhs))?;
        let rhs_value = constants.get(&picus_wire(*rhs))?;
        constant_part = (constant_part + coeff * lhs_value * rhs_value) % modulus;
    }

    for (coefficient, witness) in &expression.linear_combinations {
        let coeff = field_to_biguint(*coefficient);
        if coeff.is_zero() {
            continue;
        }
        let wire = picus_wire(*witness);
        match constants.get(&wire) {
            Some(value) => constant_part = (constant_part + &coeff * value) % modulus,
            None => match &mut unknown {
                // The same unknown wire may appear more than once; accumulate
                // its coefficients instead of giving up.
                Some((known_wire, accumulated)) if *known_wire == wire => {
                    *accumulated = (&*accumulated + coeff) % modulus;
                }
                Some(_) => return None,
                None => unknown = Some((wire, coeff % modulus)),
            },
        }
    }

    let (wire, coeff) = unknown?;
    if coeff.is_zero() {
        return None;
    }
    // coeff * wire + constant_part = 0  =>  wire = -constant_part / coeff
    let negated = (modulus - constant_part % modulus) % modulus;
    let inverse = modular_inverse(&coeff, modulus)?;
    Some((wire, (negated * inverse) % modulus))
}

/// Modular inverse over a prime modulus via Fermat's little theorem.
fn modular_inverse(value: &BigUint, modulus: &BigUint) -> Option<BigUint> {
    if value.is_zero() {
        return None;
    }
    Some(value.modpow(&(modulus - BigUint::from(2u32)), modulus))
}
