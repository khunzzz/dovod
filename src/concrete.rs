//! Recompute black-box outputs for a certificate with the ACVM's BN254 solver.

use acvm::{
    FieldElement,
    acir::{
        circuit::{Opcode, opcodes::BlackBoxFuncCall},
        native_types::WitnessMap,
    },
    pwg::{ACVM, ACVMStatus, OpcodeResolutionError},
};
use bn254_blackbox_solver::Bn254BlackBoxSolver;

use crate::certify::WitnessValues;

/// What evaluating one black box against a partial assignment gave.
pub(crate) enum BlackBoxEval {
    /// Every output, in the order `get_outputs_vec` lists them.
    Outputs(Vec<(u32, FieldElement)>),
    /// An input is not assigned yet; another pass may supply it.
    Missing,
    /// The function itself refused the inputs (e.g. a malformed curve point).
    Failed(String),
    /// The black box has no meaning that can be checked from witness values
    /// alone. Recursive verification is the case: the ACVM treats it as a
    /// no-op and only the proving system checks it, so accepting it here would
    /// let a certificate vouch for a proof nobody verified.
    Unverifiable,
}

/// Evaluate `black_box` on the values `assignment` gives its inputs.
pub(crate) fn eval_black_box(
    black_box: &BlackBoxFuncCall<FieldElement>,
    assignment: &WitnessValues,
) -> BlackBoxEval {
    if matches!(black_box, BlackBoxFuncCall::RecursiveAggregation { .. }) {
        return BlackBoxEval::Unverifiable;
    }
    let mut initial = WitnessMap::new();
    for witness in black_box.get_input_witnesses() {
        match assignment.get(&witness.witness_index()) {
            Some(value) => {
                initial.insert(witness, *value);
            }
            None => return BlackBoxEval::Missing,
        }
    }
    let opcodes = [Opcode::BlackBoxFuncCall(black_box.clone())];
    let solver = Bn254BlackBoxSolver;
    let mut acvm = ACVM::new(&solver, &opcodes, initial, &[], &[]);
    match acvm.solve() {
        ACVMStatus::Solved => {}
        ACVMStatus::Failure(OpcodeResolutionError::OpcodeNotSolvable(_)) => {
            return BlackBoxEval::Missing;
        }
        ACVMStatus::Failure(error) => return BlackBoxEval::Failed(error.to_string()),
        other => return BlackBoxEval::Failed(format!("unexpected ACVM status: {other}")),
    }
    let solved = acvm.finalize();
    let mut outputs = Vec::new();
    for witness in black_box.get_outputs_vec() {
        match solved.get(&witness) {
            Some(value) => outputs.push((witness.witness_index(), *value)),
            None => {
                return BlackBoxEval::Failed(format!(
                    "output w{} not produced",
                    witness.witness_index()
                ));
            }
        }
    }
    BlackBoxEval::Outputs(outputs)
}
