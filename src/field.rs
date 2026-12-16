//! Small conversions between `acir`'s `FieldElement` and the rest of the
//! crate. `acir` and this crate depend on different `num-bigint` majors, so
//! values cross the boundary as bytes, and only here.

use acir::{AcirField, FieldElement, circuit::opcodes::FunctionInput};
use num_bigint::BigUint;

use crate::certify::WitnessValues;

/// Convert through bytes: ACIR and DOVOD use different `num-bigint` versions.
pub(crate) fn field_modulus() -> BigUint {
    BigUint::from_bytes_be(&FieldElement::modulus().to_bytes_be())
}

/// The canonical residue in `[0, p)` as an integer.
pub(crate) fn to_biguint(value: FieldElement) -> BigUint {
    BigUint::from_bytes_be(&value.to_be_bytes())
}

/// The canonical residue, if it fits a `usize` (an index or a length).
pub(crate) fn to_usize(value: FieldElement) -> Option<usize> {
    usize::try_from(to_biguint(value)).ok()
}

/// The value of a black-box input under `values`, if assigned.
pub(crate) fn resolve(
    input: &FunctionInput<FieldElement>,
    values: &WitnessValues,
) -> Option<FieldElement> {
    match input {
        FunctionInput::Constant(value) => Some(*value),
        FunctionInput::Witness(witness) => values.get(&witness.witness_index()).copied(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn field_and_integer_arithmetic_agree_at_residue_boundaries() {
        let p = field_modulus();
        let one = FieldElement::one();
        let two = one + one;
        let values = [
            FieldElement::zero(),
            one,
            two,
            -one,
            -two,
            one / two,
            FieldElement::from(u64::MAX),
        ];
        assert_eq!(to_biguint(-one), &p - 1u8);
        for a in values {
            let x = to_biguint(a);
            assert!(x < p);
            for b in values {
                let y = to_biguint(b);
                assert_eq!(to_biguint(a + b), (&x + &y) % &p);
                assert_eq!(to_biguint(a - b), (&x + &p - &y) % &p);
                assert_eq!(to_biguint(a * b), (&x * &y) % &p);
            }
        }
    }
}
