//! Permute only the affine assertions of the generated band examples.
//! This is an experiment on the constraint set, not an execution trace.
#![forbid(unsafe_code)]

use acir::{
    FieldElement as F,
    circuit::{Opcode, Program},
};
use std::io::{self, Read, Write};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let mut state = std::env::args()
        .nth(1)
        .ok_or("expected seed")?
        .parse::<u64>()?;
    let mut raw = Vec::new();
    io::stdin().read_to_end(&mut raw)?;
    let original = Program::<F>::deserialize_program(&raw)?;
    let mut program = original.clone();
    let [c] = program.functions.as_mut_slice() else {
        return Err("expected one function".into());
    };
    let [Opcode::BrilligCall { .. }, rows @ ..] = c.opcodes.as_mut_slice() else {
        return Err("expected the generated hint".into());
    };
    if rows.is_empty()
        || !c.assert_messages.is_empty()
        || !rows
            .iter()
            .all(|op| matches!(op, Opcode::AssertZero(e) if e.mul_terms.is_empty()))
    {
        return Err("expected affine assertions without messages".into());
    }
    let mut swaps = Vec::new();
    if state != 0 {
        for i in (1..rows.len()).rev() {
            state = state.wrapping_mul(6364136223846793005).wrapping_add(1);
            let j = ((state >> 32) as usize) % (i + 1);
            rows.swap(i, j);
            swaps.push((i, j));
        }
    }
    let bytes = Program::serialize_program(&program);
    // Verify that undoing just these swaps on the emitted ACIR restores
    // everything, including parameters, wire indices, constants and hints.
    let mut restored = Program::<F>::deserialize_program(&bytes)?;
    let rows = &mut restored.functions[0].opcodes[1..];
    for (i, j) in swaps.into_iter().rev() {
        rows.swap(i, j);
    }
    if restored != original {
        return Err("round trip changed the program".into());
    }
    io::stdout().write_all(&bytes)?;
    Ok(())
}
