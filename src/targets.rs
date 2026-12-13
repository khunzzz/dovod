use std::collections::{BTreeMap, BTreeSet};

use acir::{
    FieldElement,
    circuit::{
        Circuit, Opcode, Program,
        brillig::{BrilligFunctionId, BrilligOutputs},
        opcodes::BlockType,
    },
    native_types::Witness,
};
use serde::{Deserialize, Serialize};

#[derive(Clone, Debug)]
pub(crate) struct Target {
    pub(crate) witness: Witness,
    pub(crate) category: TargetCategory,
    pub(crate) origins: Vec<TargetOrigin>,
}

#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub(crate) enum TargetCategory {
    Output,
    Intermediate,
}

#[derive(Clone, Copy, Debug)]
pub(crate) enum TargetMode {
    Returns,
    BrilligOutputs,
    Intermediates,
    All,
}

#[derive(Clone, Debug, Deserialize, Serialize)]
#[serde(tag = "kind", rename_all = "snake_case")]
pub(crate) enum TargetOrigin {
    BrilligSimpleOutput {
        opcode_index: usize,
        function_id: u32,
        function_name: Option<String>,
    },
    BrilligArrayOutput {
        opcode_index: usize,
        function_id: u32,
        function_name: Option<String>,
        array_index: usize,
    },
    ReturnValue {
        return_index: usize,
    },
    ReturnData {
        opcode_index: usize,
        return_index: usize,
    },
    Intermediate,
}

#[derive(Clone, Debug, Default, PartialEq, Eq)]
pub(crate) struct VariableInventory {
    pub(crate) witnesses: BTreeSet<Witness>,
    pub(crate) inputs: BTreeSet<Witness>,
    pub(crate) outputs: BTreeSet<Witness>,
    pub(crate) intermediates: BTreeSet<Witness>,
}

pub(crate) fn inventory(circuit: &Circuit<FieldElement>) -> VariableInventory {
    let witnesses = crate::translate::circuit_witnesses(circuit);
    let inputs = circuit
        .private_parameters
        .iter()
        .chain(&circuit.public_parameters.0)
        .copied()
        .collect::<BTreeSet<_>>();
    let outputs = output_witnesses(circuit);
    let intermediates = witnesses
        .difference(&inputs)
        .filter(|witness| !outputs.contains(witness))
        .copied()
        .collect();

    VariableInventory {
        witnesses,
        inputs,
        outputs,
        intermediates,
    }
}

pub(crate) fn output_witnesses(circuit: &Circuit<FieldElement>) -> BTreeSet<Witness> {
    let mut outputs = circuit
        .return_values
        .0
        .iter()
        .copied()
        .collect::<BTreeSet<_>>();
    for opcode in &circuit.opcodes {
        if let Opcode::MemoryInit {
            init,
            block_type: BlockType::ReturnData,
            ..
        } = opcode
        {
            outputs.extend(init.iter().copied());
        }
    }
    outputs
}

pub(crate) fn discover_targets(
    program: &Program<FieldElement>,
    circuit: &Circuit<FieldElement>,
    mode: TargetMode,
) -> Vec<Target> {
    let inventory = inventory(circuit);
    let mut targets = BTreeMap::<Witness, Target>::new();

    if matches!(mode, TargetMode::Returns | TargetMode::All) {
        collect_returns(circuit, &mut targets);
    }

    if matches!(mode, TargetMode::Intermediates | TargetMode::All) {
        for witness in inventory.intermediates.iter().copied() {
            push_target(
                &mut targets,
                witness,
                TargetCategory::Intermediate,
                TargetOrigin::Intermediate,
            );
        }
    }

    if matches!(
        mode,
        TargetMode::BrilligOutputs | TargetMode::Intermediates | TargetMode::All
    ) {
        for (opcode_index, opcode) in circuit.opcodes.iter().enumerate() {
            if let Opcode::BrilligCall { id, outputs, .. } = opcode {
                collect_brillig_outputs(
                    program,
                    &mut targets,
                    &inventory,
                    opcode_index,
                    *id,
                    outputs,
                );
            }
        }
    }

    targets.into_values().collect()
}

fn collect_returns(circuit: &Circuit<FieldElement>, targets: &mut BTreeMap<Witness, Target>) {
    for (return_index, witness) in circuit.return_values.0.iter().copied().enumerate() {
        push_target(
            targets,
            witness,
            TargetCategory::Output,
            TargetOrigin::ReturnValue { return_index },
        );
    }

    let mut return_index = circuit.return_values.0.len();
    for (opcode_index, opcode) in circuit.opcodes.iter().enumerate() {
        if let Opcode::MemoryInit {
            init,
            block_type: BlockType::ReturnData,
            ..
        } = opcode
        {
            for witness in init.iter().copied() {
                push_target(
                    targets,
                    witness,
                    TargetCategory::Output,
                    TargetOrigin::ReturnData {
                        opcode_index,
                        return_index,
                    },
                );
                return_index += 1;
            }
        }
    }
}

fn collect_brillig_outputs(
    program: &Program<FieldElement>,
    targets: &mut BTreeMap<Witness, Target>,
    inventory: &VariableInventory,
    opcode_index: usize,
    function_id: BrilligFunctionId,
    outputs: &[BrilligOutputs],
) {
    let function_name = program
        .unconstrained_functions
        .get(function_id.as_usize())
        .map(|function| function.function_name.clone())
        .filter(|name| !name.is_empty());

    for output in outputs {
        match output {
            BrilligOutputs::Simple(witness) => push_brillig_target(
                targets,
                inventory,
                *witness,
                TargetOrigin::BrilligSimpleOutput {
                    opcode_index,
                    function_id: function_id.as_u32(),
                    function_name: function_name.clone(),
                },
            ),
            BrilligOutputs::Array(witnesses) => {
                for (array_index, witness) in witnesses.iter().copied().enumerate() {
                    push_brillig_target(
                        targets,
                        inventory,
                        witness,
                        TargetOrigin::BrilligArrayOutput {
                            opcode_index,
                            function_id: function_id.as_u32(),
                            function_name: function_name.clone(),
                            array_index,
                        },
                    );
                }
            }
        }
    }
}

fn push_brillig_target(
    targets: &mut BTreeMap<Witness, Target>,
    inventory: &VariableInventory,
    witness: Witness,
    origin: TargetOrigin,
) {
    let category = if inventory.outputs.contains(&witness) {
        TargetCategory::Output
    } else if inventory.intermediates.contains(&witness) {
        TargetCategory::Intermediate
    } else {
        return;
    };
    push_target(targets, witness, category, origin);
}

fn push_target(
    targets: &mut BTreeMap<Witness, Target>,
    witness: Witness,
    category: TargetCategory,
    origin: TargetOrigin,
) {
    let target = targets.entry(witness).or_insert_with(|| Target {
        witness,
        category,
        origins: Vec::new(),
    });
    debug_assert_eq!(target.category, category);
    target.origins.push(origin);
}

#[cfg(test)]
mod tests {
    use acir::{
        AcirField,
        circuit::{PublicInputs, opcodes::BlockId},
        native_types::Expression,
    };

    use super::*;

    fn circuit() -> Circuit<FieldElement> {
        let mut sum = Expression::default();
        sum.push_addition_term(FieldElement::one(), Witness(2));
        sum.push_addition_term(-FieldElement::one(), Witness(0));
        sum.push_addition_term(-FieldElement::one(), Witness(1));

        Circuit {
            private_parameters: [Witness(0), Witness(1)].into_iter().collect(),
            return_values: PublicInputs([Witness(3)].into_iter().collect()),
            opcodes: vec![Opcode::AssertZero(sum)],
            ..Circuit::default()
        }
    }

    #[test]
    fn inventory_partitions_original_witnesses() {
        let inventory = inventory(&circuit());
        assert_eq!(inventory.witnesses.len(), 4);
        assert_eq!(inventory.inputs.len(), 2);
        assert_eq!(inventory.intermediates, BTreeSet::from([Witness(2)]));
        assert_eq!(inventory.outputs, BTreeSet::from([Witness(3)]));
    }

    #[test]
    fn all_covers_outputs_and_intermediates_without_inputs() {
        let program = Program {
            functions: vec![circuit()],
            unconstrained_functions: Vec::new(),
        };
        let targets = discover_targets(&program, &program.functions[0], TargetMode::All);
        assert_eq!(
            targets
                .iter()
                .map(|target| target.witness)
                .collect::<Vec<_>>(),
            vec![Witness(2), Witness(3)]
        );
        assert_eq!(targets[0].category, TargetCategory::Intermediate);
        assert_eq!(targets[1].category, TargetCategory::Output);
    }

    #[test]
    fn return_data_is_an_output() {
        let mut circuit = circuit();
        circuit.return_values = PublicInputs::default();
        circuit.opcodes.push(Opcode::MemoryInit {
            block_id: BlockId::new(0),
            init: vec![Witness(2)],
            block_type: BlockType::ReturnData,
        });

        let program = Program {
            functions: vec![circuit],
            unconstrained_functions: Vec::new(),
        };
        let targets = discover_targets(&program, &program.functions[0], TargetMode::Returns);
        assert_eq!(targets.len(), 1);
        assert_eq!(targets[0].witness, Witness(2));
        assert_eq!(targets[0].category, TargetCategory::Output);
        assert!(matches!(
            targets[0].origins.as_slice(),
            [TargetOrigin::ReturnData { .. }]
        ));
    }
}
