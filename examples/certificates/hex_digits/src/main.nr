unconstrained fn split(value: Field) -> [u8; 64] {
    let bytes: [u8; 32] = value.to_be_bytes();
    let mut digits = [0; 64];
    for i in 0..32 {
        digits[2 * i] = bytes[i] >> 4;
        digits[2 * i + 1] = bytes[i] & 15;
    }
    digits
}

fn main(value: Field) -> pub [u8; 64] {
    // Safety: every digit is bounded, the number is below the modulus
    // and reconstruction is constrained to equal the input.
    let digits = unsafe { split(value) };
    let modulus = std::field::modulus_be_bytes();
    let mut less = false;
    let mut acc = 0;
    for i in 0..64 {
        (digits[i] as Field).assert_max_bit_size::<4>();
        acc = acc * 16 + digits[i] as Field;
        let byte = modulus[i / 2];
        let limit = if i % 2 == 0 { byte >> 4 } else { byte & 15 };
        if !less {
            if digits[i] != limit {
                assert(digits[i] < limit);
                less = true;
            }
        }
    }
    assert(less);
    assert(acc == value);
    digits
}

#[test]
fn boundary_digits() {
    assert(main(0) == [0; 64]);
    let one = main(1);
    assert(one[63] == 1);
    for i in 0..63 {
        assert(one[i] == 0);
    }
    let top = main(-1);
    let bytes: [u8; 32] = (-1 as Field).to_be_bytes();
    for i in 0..32 {
        assert(top[2 * i] == bytes[i] >> 4);
        assert(top[2 * i + 1] == bytes[i] & 15);
    }
}
