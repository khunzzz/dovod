use acir::{
    AcirField, FieldElement as F,
    circuit::{Opcode, Program},
};
const INPUT: &[u8] = include_bytes!("../closed.bin");
// Encoded, fixed records only: no external program argument.
fn actual(mut buf: &[u8]) -> Result<Vec<Vec<F>>, &'static str> {
    let mut result = Vec::new();
    for _ in 0..20 {
        let (len, rest) = buf.split_at_checked(4).ok_or("frame")?;
        let (bytes, next) = rest
            .split_at_checked(u32::from_be_bytes(len.try_into().unwrap()) as usize)
            .ok_or("length")?;
        buf = next;
        let prog = Program::<F>::deserialize_program(bytes).map_err(|_| "decode")?;
        let [f] = prog.functions.as_slice() else {
            return Err("functions");
        };
        let n = f.opcodes.len();
        if !prog.unconstrained_functions.is_empty()
            || !f.private_parameters.is_empty()
            || !f.public_parameters.indices().is_empty()
            || !(1..=32).contains(&n)
            || f.return_values.indices() != (0..n as u32).collect::<Vec<_>>()
        {
            return Err("shape");
        }
        let mut values = Vec::new();
        for (i, op) in f.opcodes.iter().enumerate() {
            let Opcode::AssertZero(eq) = op else {
                return Err("opcode");
            };
            let [(a, w)] = eq.linear_combinations.as_slice() else {
                return Err("row");
            };
            if !eq.mul_terms.is_empty() || *a != F::one() || w.witness_index() as usize != i {
                return Err("pivot");
            }
            values.push(-eq.q_c);
        }
        result.push(values);
    }
    if !buf.is_empty() {
        return Err("tail");
    }
    Ok(result)
}
fn main() {
    for (i, row) in actual(INPUT).unwrap().iter().enumerate() {
        for (j, x) in row.iter().enumerate() {
            print!("{i},{j},0x");
            for b in x.to_be_bytes() {
                print!("{b:02x}");
            }
            println!();
        }
    }
}
#[cfg(test)]
mod tests;
