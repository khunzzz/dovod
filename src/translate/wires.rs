//! Wire enumeration over ACIR opcodes and expressions: which DOVOD signals an
//! opcode touches, and the maximum witness index used by a circuit.

use acir::{
    FieldElement,
    circuit::{Circuit, Opcode, opcodes::FunctionInput},
    native_types::{Expression, Witness},
};

use super::ir::signal_for;

pub(crate) fn opcode_wires(opcode: &Opcode<FieldElement>) -> Vec<usize> {
    let mut wires = Vec::new();
    match opcode {
        Opcode::AssertZero(expression) => wires.extend(expression_wires(expression)),
        Opcode::BlackBoxFuncCall(black_box) => {
            for witness in black_box.get_input_witnesses() {
                wires.push(signal_for(witness));
            }
            for witness in black_box.get_outputs_vec() {
                wires.push(signal_for(witness));
            }
            if let Some(predicate) = black_box.get_predicate() {
                wires.push(signal_for(predicate));
            }
        }
        Opcode::MemoryOp { op, .. } => {
            wires.push(signal_for(op.index));
            wires.push(signal_for(op.value));
        }
        Opcode::MemoryInit { init, .. } => {
            for witness in init {
                wires.push(signal_for(*witness));
            }
        }
        Opcode::BrilligCall { .. } => {}
        Opcode::Call {
            inputs,
            outputs,
            predicate,
            ..
        } => {
            for witness in inputs {
                wires.push(signal_for(*witness));
            }
            for witness in outputs {
                wires.push(signal_for(*witness));
            }
            wires.extend(expression_wires(predicate));
        }
    }
    wires
}

pub(super) fn expression_wires(expression: &Expression<FieldElement>) -> Vec<usize> {
    let mut wires = Vec::new();
    for (_, lhs, rhs) in &expression.mul_terms {
        wires.push(signal_for(*lhs));
        wires.push(signal_for(*rhs));
    }
    for (_, witness) in &expression.linear_combinations {
        wires.push(signal_for(*witness));
    }
    wires
}

pub(super) fn function_input_wires(input: &FunctionInput<FieldElement>) -> Vec<usize> {
    match input {
        FunctionInput::Witness(witness) => vec![signal_for(*witness)],
        FunctionInput::Constant(_) => Vec::new(),
    }
}

pub(crate) fn circuit_witnesses(
    circuit: &Circuit<FieldElement>,
) -> std::collections::BTreeSet<Witness> {
    let mut witnesses = std::collections::BTreeSet::new();

    for witness in &circuit.private_parameters {
        witnesses.insert(*witness);
    }
    for witness in &circuit.public_parameters.0 {
        witnesses.insert(*witness);
    }
    for witness in &circuit.return_values.0 {
        witnesses.insert(*witness);
    }

    for opcode in &circuit.opcodes {
        match opcode {
            Opcode::AssertZero(expression) => observe_expression(&mut witnesses, expression),
            Opcode::BlackBoxFuncCall(black_box) => {
                witnesses.extend(black_box.get_input_witnesses());
                witnesses.extend(black_box.get_outputs_vec());
                if let Some(predicate) = black_box.get_predicate() {
                    witnesses.insert(predicate);
                }
            }
            Opcode::MemoryOp { op, .. } => {
                witnesses.insert(op.index);
                witnesses.insert(op.value);
            }
            Opcode::MemoryInit { init, .. } => witnesses.extend(init.iter().copied()),
            Opcode::BrilligCall {
                inputs,
                outputs,
                predicate,
                ..
            } => {
                for input in inputs {
                    match input {
                        acir::circuit::brillig::BrilligInputs::Single(expression) => {
                            observe_expression(&mut witnesses, expression);
                        }
                        acir::circuit::brillig::BrilligInputs::Array(expressions) => {
                            for expression in expressions {
                                observe_expression(&mut witnesses, expression);
                            }
                        }
                        acir::circuit::brillig::BrilligInputs::MemoryArray(_) => {}
                    }
                }
                for output in outputs {
                    match output {
                        acir::circuit::brillig::BrilligOutputs::Simple(witness) => {
                            witnesses.insert(*witness);
                        }
                        acir::circuit::brillig::BrilligOutputs::Array(output_witnesses) => {
                            witnesses.extend(output_witnesses.iter().copied());
                        }
                    }
                }
                observe_expression(&mut witnesses, predicate);
            }
            Opcode::Call {
                inputs,
                outputs,
                predicate,
                ..
            } => {
                witnesses.extend(inputs.iter().copied());
                witnesses.extend(outputs.iter().copied());
                observe_expression(&mut witnesses, predicate);
            }
        }
    }

    witnesses
}

pub(super) fn max_witness_index(circuit: &Circuit<FieldElement>) -> Option<u32> {
    circuit_witnesses(circuit)
        .last()
        .map(Witness::witness_index)
}

fn observe_expression(
    witnesses: &mut std::collections::BTreeSet<Witness>,
    expression: &Expression<FieldElement>,
) {
    for (_, lhs, rhs) in &expression.mul_terms {
        witnesses.insert(*lhs);
        witnesses.insert(*rhs);
    }
    for (_, witness) in &expression.linear_combinations {
        witnesses.insert(*witness);
    }
}
