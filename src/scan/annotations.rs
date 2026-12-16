//! Attach ABI names, source locations and bounded witness lists to reports.
use acir::{
    FieldElement,
    circuit::{Circuit, Opcode},
};
use std::collections::{BTreeSet, HashSet};

use crate::debug_info::{AbiNaming, ProgramDebugData};
use crate::report::TargetSourceLocation;
use crate::targets::{Target, TargetOrigin};
use crate::translate;

pub(super) struct TargetAnnotations {
    pub(super) abi_name: Option<String>,
    pub(super) source_locations: Vec<TargetSourceLocation>,
}

/// Best-effort source-level context for a target: its ABI name (return slot or
/// parameter path) and the source positions where the witness is produced
/// (Brillig call sites) and constrained (opcodes referencing it). All of it
/// degrades to nothing on sanitized artifacts.
pub(super) fn annotate_target(
    target: &Target,
    circuit: &Circuit<FieldElement>,
    circuit_index: usize,
    abi_naming: Option<&AbiNaming>,
    debug: Option<&ProgramDebugData>,
) -> TargetAnnotations {
    const MAX_CONSTRAINT_SITES: usize = 4;

    let abi_name = abi_naming.and_then(|naming| {
        target
            .origins
            .iter()
            .find_map(|origin| match origin {
                TargetOrigin::ReturnValue { return_index }
                | TargetOrigin::ReturnData { return_index, .. } => {
                    naming.return_name(*return_index).map(str::to_owned)
                }
                TargetOrigin::Intermediate
                | TargetOrigin::BrilligSimpleOutput { .. }
                | TargetOrigin::BrilligArrayOutput { .. } => None,
            })
            .or_else(|| {
                naming
                    .parameter_name(target.witness.witness_index())
                    .map(str::to_owned)
            })
    });

    let mut source_locations = Vec::new();
    let Some(debug) = debug else {
        return TargetAnnotations {
            abi_name,
            source_locations,
        };
    };

    let mut seen = HashSet::new();
    for origin in &target.origins {
        let (opcode_index, role) = match origin {
            TargetOrigin::BrilligSimpleOutput {
                opcode_index,
                function_name,
                ..
            }
            | TargetOrigin::BrilligArrayOutput {
                opcode_index,
                function_name,
                ..
            } => (
                *opcode_index,
                match function_name {
                    Some(name) => format!("unconstrained hint `{name}` called at"),
                    None => "unconstrained hint called at".to_owned(),
                },
            ),
            TargetOrigin::ReturnValue { .. } | TargetOrigin::Intermediate => continue,
            TargetOrigin::ReturnData { opcode_index, .. } => {
                (*opcode_index, "returned at".to_owned())
            }
        };
        if let Some(location) = debug.opcode_location(circuit_index, opcode_index)
            && seen.insert((location.file.clone(), location.line, location.column))
        {
            source_locations.push(TargetSourceLocation { role, location });
        }
    }

    // Opcodes that mention the target witness show where (or whether!) it is
    // constrained. Brillig calls are skipped: they never constrain anything.
    let wire = translate::signal_for(target.witness);
    let mut constraint_sites = 0;
    for (opcode_index, opcode) in circuit.opcodes.iter().enumerate() {
        if matches!(opcode, Opcode::BrilligCall { .. }) {
            continue;
        }
        if !translate::opcode_wires(opcode).contains(&wire) {
            continue;
        }
        if let Some(location) = debug.opcode_location(circuit_index, opcode_index)
            && seen.insert((location.file.clone(), location.line, location.column))
        {
            source_locations.push(TargetSourceLocation {
                role: "constrained at".to_owned(),
                location,
            });
            constraint_sites += 1;
            if constraint_sites == MAX_CONSTRAINT_SITES {
                break;
            }
        }
    }

    TargetAnnotations {
        abi_name,
        source_locations,
    }
}

/// Witnesses propagation left open, capped so a large circuit cannot flood the
/// report.
pub(super) fn undetermined_witnesses(
    model: &translate::AcirModel,
    witnesses: &BTreeSet<acir::native_types::Witness>,
) -> Vec<u32> {
    const MAX_LISTED: usize = 64;

    witnesses
        .iter()
        .filter(|witness| {
            !model
                .fixed_known_signals
                .contains(&translate::signal_for(**witness))
        })
        .map(|witness| witness.witness_index())
        .take(MAX_LISTED)
        .collect()
}

pub(super) fn fixed_witness_indices(model: &translate::AcirModel) -> Vec<u32> {
    let mut witnesses = model
        .input_indices
        .iter()
        .filter_map(|wire| wire.checked_sub(1).map(|witness| witness as u32))
        .collect::<Vec<_>>();
    witnesses.sort_unstable();
    witnesses
}
