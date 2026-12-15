//! Shared IR-emission helpers: the witness -> Picus wire mapping, the
//! self-composition variable naming scheme and modular coefficient utilities.

use std::collections::BTreeSet;

use crate::model::{Constraint, ProductTerm, Term};
use acir::{AcirField, FieldElement, native_types::Witness};
use num_bigint::BigUint;
use num_traits::{One, Zero};

pub(crate) use crate::field::field_modulus;

pub(crate) fn picus_wire(witness: Witness) -> usize {
    witness.witness_index() as usize + 1
}

pub(crate) fn target_signal(witness: Witness) -> usize {
    picus_wire(witness)
}

pub(super) fn var_name(wire: usize, is_alt: bool, input_indices: &BTreeSet<usize>) -> String {
    if is_alt && !input_indices.contains(&wire) {
        format!("y{wire}")
    } else {
        format!("x{wire}")
    }
}

pub(super) fn field_to_biguint(field: FieldElement) -> BigUint {
    BigUint::from_bytes_be(&field.to_be_bytes()) % field_modulus()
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
