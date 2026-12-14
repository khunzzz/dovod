use std::{fs::File, path::Path};

use acir::{
    AcirField, FieldElement,
    circuit::{
        Circuit, Opcode, Program, PublicInputs,
        brillig::BrilligOutputs,
        opcodes::{BlockId, BlockType},
    },
    native_types::{Expression, Witness},
};
use base64::{Engine, engine::general_purpose::STANDARD};
use clap::Parser;
use color_eyre::eyre::{Context, Result};
use serde::Deserialize;

#[derive(Parser)]
struct Args {
    #[arg(long)]
    out: std::path::PathBuf,
    #[arg(long)]
    template: std::path::PathBuf,
}

#[derive(Deserialize)]
struct Template {
    #[serde(deserialize_with = "Program::deserialize_program_base64")]
    bytecode: Program<FieldElement>,
    noir_version: Option<String>,
}

fn main() -> Result<()> {
    let args = Args::parse();
    let template: Template = serde_json::from_reader(File::open(&args.template)?)?;
    let noir_version = template.noir_version;
    std::fs::create_dir_all(&args.out)?;

    let fixtures = vec![
        ("strong_sum", plain(strong_sum())),
        (
            "weak_only_hint",
            with_brillig(&template.bytecode, weak_only()),
        ),
        ("output_nondet_boolean", plain(output_nondet_boolean())),
        ("no_outputs", plain(no_outputs())),
        ("no_solution", plain(no_solution())),
        ("unique_incorrect", plain(unique_incorrect())),
        ("return_data", plain(return_data())),
        ("internal_only", plain(internal_only())),
    ];
    for (name, program) in fixtures {
        write(&args.out, name, &program, noir_version.as_deref())?;
    }

    for size in [8usize, 32, 128, 512] {
        write(
            &args.out,
            &format!("scale_chain_{size}"),
            &plain(scale_chain(size)),
            noir_version.as_deref(),
        )?;
    }
    Ok(())
}

fn plain(circuit: Circuit<FieldElement>) -> Program<FieldElement> {
    Program {
        functions: vec![circuit],
        unconstrained_functions: Vec::new(),
    }
}

fn with_brillig(
    template: &Program<FieldElement>,
    circuit: Circuit<FieldElement>,
) -> Program<FieldElement> {
    Program {
        functions: vec![circuit],
        unconstrained_functions: template.unconstrained_functions.clone(),
    }
}

fn write(
    out: &Path,
    name: &str,
    program: &Program<FieldElement>,
    noir_version: Option<&str>,
) -> Result<()> {
    let path = out.join(format!("{name}.json"));
    let file =
        File::create(&path).wrap_err_with(|| format!("failed to create {}", path.display()))?;
    serde_json::to_writer_pretty(
        file,
        &serde_json::json!({
            "noir_version": noir_version,
            "bytecode": STANDARD.encode(Program::serialize_program(program)),
        }),
    )?;
    Ok(())
}

fn strong_sum() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0), Witness(1)].into_iter().collect(),
        return_values: PublicInputs([Witness(3)].into_iter().collect()),
        opcodes: vec![
            linear(&[(1, 2), (-1, 0), (-1, 1)], 0),
            linear(&[(1, 3), (-1, 2)], 0),
        ],
        ..Circuit::default()
    }
}

fn weak_only() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        return_values: PublicInputs([Witness(1)].into_iter().collect()),
        opcodes: vec![
            brillig_call(Witness(1)),
            brillig_call(Witness(2)),
            boolean(Witness(2)),
            linear(&[(1, 1), (-1, 0), (1, 2), (-1, 2)], -1),
        ],
        ..Circuit::default()
    }
}

fn brillig_call(output: Witness) -> Opcode<FieldElement> {
    let mut input = Expression::default();
    input.push_addition_term(FieldElement::one(), Witness(0));
    Opcode::BrilligCall {
        id: acir::circuit::brillig::BrilligFunctionId::new(0),
        inputs: vec![acir::circuit::brillig::BrilligInputs::Single(input)],
        outputs: vec![BrilligOutputs::Simple(output)],
        predicate: Expression::default(),
    }
}

fn output_nondet_boolean() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        return_values: PublicInputs([Witness(1)].into_iter().collect()),
        opcodes: vec![boolean(Witness(1))],
        ..Circuit::default()
    }
}

fn no_outputs() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0), Witness(1)].into_iter().collect(),
        opcodes: vec![linear(&[(1, 0), (1, 1)], -20)],
        ..Circuit::default()
    }
}

fn no_solution() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        return_values: PublicInputs([Witness(1)].into_iter().collect()),
        opcodes: vec![linear(&[(1, 1), (-1, 0)], 0), linear(&[], 1)],
        ..Circuit::default()
    }
}

fn unique_incorrect() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0), Witness(1)].into_iter().collect(),
        return_values: PublicInputs([Witness(3)].into_iter().collect()),
        opcodes: vec![
            linear(&[(1, 2), (-1, 0), (-1, 1)], 0),
            linear(&[(1, 3), (-1, 2)], -1),
        ],
        ..Circuit::default()
    }
}

fn return_data() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        opcodes: vec![
            linear(&[(1, 1), (-1, 0)], -1),
            Opcode::MemoryInit {
                block_id: BlockId::new(0),
                init: vec![Witness(1)],
                block_type: BlockType::ReturnData,
            },
        ],
        ..Circuit::default()
    }
}

fn internal_only() -> Circuit<FieldElement> {
    Circuit {
        private_parameters: [Witness(0)].into_iter().collect(),
        opcodes: vec![boolean(Witness(1))],
        ..Circuit::default()
    }
}

fn scale_chain(size: usize) -> Circuit<FieldElement> {
    let last = size + 1;
    let mut opcodes = vec![linear(&[(1, 2), (-1, 0), (-1, 1)], 0)];
    for witness in 3..=last {
        opcodes.push(linear(
            &[(1, witness as u32), (-1, witness as u32 - 1), (-1, 0)],
            0,
        ));
    }
    Circuit {
        private_parameters: [Witness(0), Witness(1)].into_iter().collect(),
        return_values: PublicInputs([Witness(last as u32)].into_iter().collect()),
        opcodes,
        ..Circuit::default()
    }
}

fn linear(terms: &[(i128, u32)], constant: i128) -> Opcode<FieldElement> {
    let mut expression = Expression::default();
    for (coefficient, witness) in terms {
        expression.push_addition_term(field(*coefficient), Witness(*witness));
    }
    expression.q_c = field(constant);
    Opcode::AssertZero(expression)
}

fn boolean(witness: Witness) -> Opcode<FieldElement> {
    let mut expression = Expression::default();
    expression.push_multiplication_term(FieldElement::one(), witness, witness);
    expression.push_addition_term(-FieldElement::one(), witness);
    Opcode::AssertZero(expression)
}

fn field(value: i128) -> FieldElement {
    let magnitude = FieldElement::from(value.unsigned_abs());
    if value < 0 { -magnitude } else { magnitude }
}
