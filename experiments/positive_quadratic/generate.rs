//! Two families of positive identities; no external source programs or templates.
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode, Program, PublicInputs},
    native_types::{Expression, Witness},
};
use base64::{Engine, engine::general_purpose::STANDARD};
use std::{fs, path::PathBuf};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let dir = PathBuf::from(
        std::env::args_os()
            .nth(1)
            .ok_or("supply a fresh directory")?,
    );
    fs::create_dir(&dir)?;
    for family in ["A", "B"] {
        for a in [1u32, 2, 3, 5, 7, 11] {
            let (x, t, u, y) = (Witness(0), Witness(1), Witness(2), Witness(3));
            let k = F::from(a);
            let one = F::one();
            let mut root = Expression::default();
            root.push_multiplication_term(one, t, t);
            let mut shift = Expression::default();
            shift.push_addition_term(one, u);
            shift.push_addition_term(-one, x);
            shift.push_addition_term(-k, t);
            let mut out = Expression::default();
            out.push_addition_term(one, y);
            out.push_multiplication_term(-one, u, u);
            out.push_multiplication_term(k + k, x, t);
            if family == "A" {
                root.push_addition_term(-one, t);
                out.push_addition_term(k * k, t);
            } else {
                root.push_multiplication_term(-one, x, x);
            }
            let mut opcodes: Vec<_> = [root, shift, out]
                .into_iter()
                .map(Opcode::AssertZero)
                .collect();
            if family == "B" {
                opcodes.reverse();
            }
            let circuit = Circuit {
                public_parameters: PublicInputs([x].into()),
                return_values: PublicInputs([y].into()),
                opcodes,
                ..Circuit::default()
            };
            let program = Program {
                functions: vec![circuit],
                unconstrained_functions: vec![],
            };
            let encoded = STANDARD.encode(Program::serialize_program(&program));
            let data = serde_json::json!({"bytecode":encoded});
            fs::write(
                dir.join(format!("{family}_{a}.json")),
                serde_json::to_vec(&data)?,
            )?;
        }
    }
    Ok(())
}
