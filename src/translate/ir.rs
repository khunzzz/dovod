//! Shared IR-emission helpers: the mapping from ACIR witnesses to signals, the
//! self-composition variable naming scheme and modular coefficient utilities.

use std::collections::BTreeSet;

use crate::model::{Constraint, ProductTerm, Term};
use acir::{AcirField, FieldElement, native_types::Witness};
use num_bigint::BigUint;
use num_traits::{One, Zero};

pub(super) use crate::field::{field_modulus, to_biguint};

/// Signal 0 denotes the unit, so ACIR witness 0 maps to signal 1.
pub(crate) fn signal_for(witness: Witness) -> usize {
    witness.witness_index() as usize + 1
}

pub(super) fn var_name(wire: usize, is_alt: bool, input_indices: &BTreeSet<usize>) -> String {
    if is_alt && !input_indices.contains(&wire) {
        format!("y{wire}")
    } else {
        format!("x{wire}")
    }
}

pub(super) fn neg_mod_coeff(value: &BigUint) -> BigUint {
    let modulus = field_modulus();
    let reduced = value % &modulus;
    if reduced.is_zero() {
        BigUint::zero()
    } else {
        modulus - reduced
    }
}

pub(super) fn constant_fits_in_bits(value: FieldElement, num_bits: u32) -> bool {
    num_bits >= FieldElement::max_num_bits() || value.num_bits() <= num_bits
}

pub(super) fn boolean_wire_constraint(
    wire: usize,
    is_alt: bool,
    input_indices: &BTreeSet<usize>,
) -> Constraint {
    let var = var_name(wire, is_alt, input_indices);
    Constraint::NonLinear {
        lhs_terms: vec![ProductTerm {
            coeff: BigUint::one(),
            var_a: var.clone(),
            var_b: var.clone(),
        }],
        rhs_terms: vec![Term {
            coeff: BigUint::one(),
            var,
        }],
    }
}
