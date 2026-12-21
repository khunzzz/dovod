//! ACIR -> DOVOD constraints.
//!
//! This module owns the model (`AcirModel`), the per-opcode translation
//! driver (`build_model`), cone-of-influence slicing and unsupported-opcode
//! tracking. Per-opcode constraint emission lives in the submodules:
//!
//! - `expr`          — `AssertZero` expressions (linear + nonlinear)
//! - `range`         — `RANGE` bit decomposition
//! - `bitwise`       — `AND`/`XOR` via bit decomposition
//! - `memory`        — `MemoryOp`/`MemoryInit` one-hot selector model
//! - `determinism`   — determinism abstraction for other black boxes (Tier 2)
//! - `uniqueness`    — uniqueness propagation (determined-wire lemmas)
//! - `known`         — constant propagation
//! - `query`         — model access, dependency index and constraint slices
//! - `ir`            — wire mapping, variable naming, coefficient helpers
//! - `wires`         — wire enumeration over opcodes/expressions

use std::{
    collections::{BTreeMap, BTreeSet, HashMap},
    ops::Range,
};

use crate::model::Constraint;
use acir::{
    AcirField, FieldElement,
    circuit::{
        Circuit, Opcode,
        opcodes::{BlackBoxFuncCall, BlockId},
    },
};
use num_bigint::BigUint;

mod bitwise;
mod determinism;
mod expr;
pub(crate) mod guarded;
mod ir;
mod known;
mod memory;
pub(crate) mod quadratic;
mod query;
mod range;
mod uniqueness;
mod wires;

#[cfg(test)]
mod soundness_tests;
#[cfg(test)]
mod tests;

pub(crate) use ir::signal_for;
pub(crate) use uniqueness::{RankBudget, rank_by_last_use};
pub(crate) use wires::{OpcodeIndex, Worklist, circuit_witnesses, opcode_wires};

use bitwise::{BitwiseCall, BitwiseOp, bitwise_constraint_group};
use determinism::{call_determinism_group, determinism_constraint_group};
use expr::expression_to_ir;
use known::infer_constant_signals;
use memory::memory_constraint_group;
use query::WireIndex;
use range::{allocate_range_aux_wires, range_constraints};
use uniqueness::infer_fixed_known_signals;
use wires::{expression_wires, function_input_wires, max_witness_index};

/// One translated opcode: the wires it touches plus the constraints emitted
/// for the original and alternative self-composition copies.
type TranslatedGroup = Result<(Vec<usize>, Vec<Constraint>, Vec<Constraint>), String>;

#[derive(Clone, Debug)]
pub(crate) struct AcirModel {
    pub(crate) n_wires: usize,
    pub(crate) input_indices: BTreeSet<usize>,
    pub(crate) orig_constraints: Vec<Constraint>,
    pub(crate) alt_constraints: Vec<Constraint>,
    /// Counts only, with no SMT terms, exclusively for --no-solve.
    pub(crate) report_memory_constraints: usize,
    pub(crate) unsupported_reasons: Vec<String>,
    pub(crate) abstracted_reasons: Vec<String>,
    pub(crate) fixed_known_signals: BTreeSet<usize>,
    /// Wires provably equal to a concrete field element. Used both to pin them
    /// in the query and to cut the cone of influence without losing their
    /// value (see `target_constraints_at`).
    pub(crate) constant_signals: BTreeMap<usize, BigUint>,
    /// Exclusive upper bound of the wires that map back to ACIR witnesses.
    /// Everything at or above it is a decomposition/selector wire this crate
    /// invented, which must not be reported as part of a counterexample.
    pub(crate) witness_wire_limit: usize,
    constraint_groups: Vec<ConstraintGroup>,
    /// Constraint groups that mention no wire, so no cone can ever reach them.
    /// They are added to every query instead.
    global_groups: Vec<ConstraintGroup>,
    unsupported_issues: Vec<UnsupportedIssue>,
    abstracted_issues: Vec<AbstractionIssue>,
    dependency_edges: Vec<Vec<usize>>,
    pub(crate) opcode_index: OpcodeIndex,
    /// Wire -> the dependency edges and constraint groups that mention it,
    /// built on first use. Without it every local window rescanned every edge
    /// and every group, and refinement spent its whole budget building
    /// windows: on a 50k-opcode circuit it issued six queries in two minutes.
    wire_index: std::sync::OnceLock<WireIndex>,
}

#[derive(Clone, Copy, Debug)]
pub(crate) enum FixedMode {
    Public,
    AllParams,
}

/// Knobs that change how faithfully opcodes are translated.
#[derive(Clone, Copy, Debug)]
pub(crate) struct ModelOptions {
    pub(crate) fixed_mode: FixedMode,
    /// Widest `RANGE` still expanded into an exact bit decomposition.
    ///
    /// A `RANGE(n)` costs `n` boolean wires plus a weighted-sum constraint, in
    /// *both* self-composition copies. Noir emits wide ranges routinely — a
    /// single `Field` truncation produces `RANGE(222)` — and a query carrying a
    /// few of those puts hundreds of boolean unknowns into one Groebner basis
    /// computation, where cvc5 exhausts memory rather than time. Above this
    /// width the range is dropped instead, which is a relaxation: it only adds
    /// solutions, so `verified` stays sound while `unsafe` gains the same
    /// caveat the determinism abstraction carries. Wide ranges are also the
    /// least informative ones - `RANGE(222)` excludes a vanishing fraction of
    /// the field.
    pub(crate) max_range_bits: u32,
}

impl Default for ModelOptions {
    fn default() -> Self {
        Self {
            fixed_mode: FixedMode::AllParams,
            max_range_bits: 64,
        }
    }
}

#[derive(Clone, Debug)]
pub(crate) struct UnsupportedIssue {
    pub(crate) index: usize,
    pub(crate) reason: String,
    wires: Vec<usize>,
}

impl UnsupportedIssue {
    /// Omission is safe for a relation with no state transition. A malformed
    /// memory access has no valid block state; don't certify through it.
    pub(crate) fn blocks(&self, circuit: &Circuit<FieldElement>) -> bool {
        !matches!(
            circuit.opcodes[self.index],
            Opcode::Call { .. } | Opcode::BlackBoxFuncCall(_)
        )
    }
}

// A deterministic black box that we do not translate exactly, but model with a
// determinism (uninterpreted-function) abstraction instead of blocking the
// target. Tracked separately from unsupported issues so we can annotate any
// target whose verdict depended on the abstraction. See docs/SOUNDNESS.md.
#[derive(Clone, Debug)]
struct AbstractionIssue {
    reason: String,
    wires: Vec<usize>,
}

#[derive(Clone, Debug)]
struct ConstraintGroup {
    // All IR constraints emitted for one ACIR opcode. Keeping the wire set and
    // ranges lets us later slice a per-target query without losing aux wires.
    wires: Vec<usize>,
    orig_range: Range<usize>,
    alt_range: Range<usize>,
}

#[cfg(test)]
pub(crate) fn build_model(circuit: &Circuit<FieldElement>, options: ModelOptions) -> AcirModel {
    build_model_with_calls(circuit, options, &BTreeSet::new())
}

/// Как `build_model`, но со списком уже доказанных детерминированными схем,
/// на которые ссылается `Opcode::Call`. Список приходит снаружи, потому что
/// доказательство даёт решатель, а переводчик лишь пользуется результатом.
pub(crate) fn build_model_with_calls(
    circuit: &Circuit<FieldElement>,
    options: ModelOptions,
    deterministic_calls: &BTreeSet<u32>,
) -> AcirModel {
    build_scan_model(circuit, options, deterministic_calls, false)
}

pub(crate) fn build_scan_model(
    circuit: &Circuit<FieldElement>,
    options: ModelOptions,
    deterministic_calls: &BTreeSet<u32>,
    no_solve: bool,
) -> AcirModel {
    let fixed_mode = options.fixed_mode;
    let mut input_indices = BTreeSet::new();
    input_indices.insert(0);

    if matches!(fixed_mode, FixedMode::AllParams) {
        for witness in &circuit.private_parameters {
            input_indices.insert(signal_for(*witness));
        }
    }

    for witness in &circuit.public_parameters.0 {
        input_indices.insert(signal_for(*witness));
    }

    let mut orig_constraints = Vec::new();
    let mut alt_constraints = Vec::new();
    let mut unsupported_issues = Vec::new();
    let mut abstracted_issues = Vec::new();
    let mut dependency_edges = Vec::new();
    let mut constraint_groups = Vec::new();
    let mut global_groups = Vec::new();
    let mut next_aux_wire = max_witness_index(circuit).map_or(1, |index| index as usize + 2);
    let witness_wire_limit = next_aux_wire;
    let mut memory_blocks = HashMap::<BlockId, Vec<usize>>::new();
    let mut report_memory = memory::ReportMemory::default();

    for (opcode_index, opcode) in circuit.opcodes.iter().enumerate() {
        // Invalid accesses still go through the ordinary error path.
        if no_solve
            && let Opcode::MemoryOp { block_id, op } = opcode
            && let Some(cells) = memory_blocks.get(block_id)
            && !cells.is_empty()
        {
            let edge =
                report_memory.access(*block_id, op, cells, &mut next_aux_wire, &input_indices);
            push_dependency_edge(&mut dependency_edges, edge);
            continue;
        }
        match opcode {
            Opcode::AssertZero(expression) => {
                let wires = expression_wires(expression);
                push_dependency_edge(&mut dependency_edges, wires.clone());
                let orig = expression_to_ir(expression, false, &input_indices)
                    .into_iter()
                    .collect();
                let alt = expression_to_ir(expression, true, &input_indices)
                    .into_iter()
                    .collect();
                push_constraint_group(
                    &mut orig_constraints,
                    &mut alt_constraints,
                    &mut constraint_groups,
                    &mut global_groups,
                    wires,
                    orig,
                    alt,
                );
            }
            Opcode::BlackBoxFuncCall(black_box) => match black_box {
                BlackBoxFuncCall::AND {
                    lhs,
                    rhs,
                    num_bits,
                    output,
                }
                | BlackBoxFuncCall::XOR {
                    lhs,
                    rhs,
                    num_bits,
                    output,
                } => {
                    let op = if matches!(black_box, BlackBoxFuncCall::AND { .. }) {
                        BitwiseOp::And
                    } else {
                        BitwiseOp::Xor
                    };
                    let call = BitwiseCall {
                        op,
                        lhs: *lhs,
                        rhs: *rhs,
                        output: *output,
                        num_bits: *num_bits,
                    };
                    match bitwise_constraint_group(&call, &mut next_aux_wire, &input_indices) {
                        Ok((wires, orig, alt)) => {
                            push_dependency_edge(&mut dependency_edges, wires.clone());
                            push_constraint_group(
                                &mut orig_constraints,
                                &mut alt_constraints,
                                &mut constraint_groups,
                                &mut global_groups,
                                wires,
                                orig,
                                alt,
                            );
                        }
                        Err(reason) => push_unsupported_issue(
                            &mut unsupported_issues,
                            &mut dependency_edges,
                            opcode_index,
                            reason,
                            opcode_wires(opcode),
                        ),
                    }
                }
                BlackBoxFuncCall::RANGE { input, num_bits }
                    if *num_bits > options.max_range_bits
                        && *num_bits < FieldElement::max_num_bits() =>
                {
                    let wires = function_input_wires(input);
                    if !wires.is_empty() {
                        push_dependency_edge(&mut dependency_edges, wires.clone());
                        abstracted_issues.push(AbstractionIssue {
                            reason: format!(
                                "opcode {opcode_index}: RANGE({num_bits}) dropped, wider than the \
                                 {}-bit bit-decomposition budget",
                                options.max_range_bits
                            ),
                            wires,
                        });
                    }
                }
                BlackBoxFuncCall::RANGE { input, num_bits } => {
                    let aux_wires =
                        match allocate_range_aux_wires(*input, *num_bits, &mut next_aux_wire) {
                            Ok(aux_wires) => aux_wires,
                            Err(reason) => {
                                push_unsupported_issue(
                                    &mut unsupported_issues,
                                    &mut dependency_edges,
                                    opcode_index,
                                    reason,
                                    opcode_wires(opcode),
                                );
                                continue;
                            }
                        };
                    let mut wires = function_input_wires(input);
                    wires.extend(aux_wires.iter().copied());
                    push_dependency_edge(&mut dependency_edges, wires.clone());

                    let orig = match range_constraints(
                        *input,
                        *num_bits,
                        &aux_wires,
                        false,
                        &input_indices,
                    ) {
                        Ok(constraints) => constraints,
                        Err(reason) => {
                            push_unsupported_issue(
                                &mut unsupported_issues,
                                &mut dependency_edges,
                                opcode_index,
                                reason,
                                opcode_wires(opcode),
                            );
                            continue;
                        }
                    };
                    let alt = match range_constraints(
                        *input,
                        *num_bits,
                        &aux_wires,
                        true,
                        &input_indices,
                    ) {
                        Ok(constraints) => constraints,
                        Err(reason) => {
                            push_unsupported_issue(
                                &mut unsupported_issues,
                                &mut dependency_edges,
                                opcode_index,
                                reason,
                                opcode_wires(opcode),
                            );
                            continue;
                        }
                    };
                    push_constraint_group(
                        &mut orig_constraints,
                        &mut alt_constraints,
                        &mut constraint_groups,
                        &mut global_groups,
                        wires,
                        orig,
                        alt,
                    );
                }
                // Black boxes on the functional allow-list are deterministic
                // pure functions of their inputs (hashes, ECDSA, ...). Rather
                // than blocking the target as unsupported, abstract them:
                // forget the function, keep only that equal inputs force equal
                // outputs. Curve opcodes are deliberately not on that list —
                // ACIR does not enforce their preconditions, so they are not
                // functions. Omit the relation rather than asserting equality.
                _ => match determinism_constraint_group(black_box, &input_indices) {
                    Some((wires, orig)) => {
                        push_dependency_edge(&mut dependency_edges, wires.clone());
                        abstracted_issues.push(AbstractionIssue {
                            reason: format!(
                                "opcode {opcode_index}: deterministic black box {} modeled by \
                                 determinism abstraction (output is a pure function of its inputs)",
                                black_box.name()
                            ),
                            wires: wires.clone(),
                        });
                        push_constraint_group(
                            &mut orig_constraints,
                            &mut alt_constraints,
                            &mut constraint_groups,
                            &mut global_groups,
                            wires,
                            orig,
                            Vec::new(),
                        );
                    }
                    None => push_unsupported_issue(
                        &mut unsupported_issues,
                        &mut dependency_edges,
                        opcode_index,
                        format!(
                            "unsupported black box {} (not a function of its inputs, \
                             or no outputs to abstract)",
                            black_box.name()
                        ),
                        opcode_wires(opcode),
                    ),
                },
            },
            Opcode::BrilligCall { .. } => {}
            Opcode::MemoryOp { block_id, op } => match memory_constraint_group(
                *block_id,
                op,
                &mut memory_blocks,
                &mut next_aux_wire,
                &input_indices,
            ) {
                Ok((wires, orig, alt)) => {
                    push_dependency_edge(&mut dependency_edges, wires.clone());
                    push_constraint_group(
                        &mut orig_constraints,
                        &mut alt_constraints,
                        &mut constraint_groups,
                        &mut global_groups,
                        wires,
                        orig,
                        alt,
                    );
                }
                Err(reason) => {
                    // Never let a later access read a pre-failure snapshot. Only
                    // a new MemoryInit can establish the state of this block.
                    memory_blocks.remove(block_id);
                    push_unsupported_issue(
                        &mut unsupported_issues,
                        &mut dependency_edges,
                        opcode_index,
                        reason,
                        opcode_wires(opcode),
                    );
                }
            },
            Opcode::MemoryInit { block_id, init, .. } => {
                report_memory.reset(*block_id);
                memory_blocks.insert(
                    *block_id,
                    init.iter().copied().map(signal_for).collect::<Vec<_>>(),
                );
            }
            Opcode::Call {
                id,
                inputs,
                outputs,
                predicate,
            } => {
                let callee_proved = deterministic_calls.contains(&(id.as_usize() as u32));
                // Предикат сам по себе может нести свободу, поэтому его сигналы
                // входят в число входов вызова.
                let mut input_wires = inputs.iter().copied().map(signal_for).collect::<Vec<_>>();
                input_wires.extend(expression_wires(predicate));
                let output_wires = outputs.iter().copied().map(signal_for).collect::<Vec<_>>();
                match callee_proved
                    .then(|| call_determinism_group(input_wires, output_wires, &input_indices))
                    .flatten()
                {
                    Some((wires, orig)) => {
                        push_dependency_edge(&mut dependency_edges, wires.clone());
                        abstracted_issues.push(AbstractionIssue {
                            reason: format!(
                                "opcode {opcode_index}: call to ACIR function {} modeled by determinism \
                                 abstraction (its returns were proved unique given its parameters)",
                                id.as_usize()
                            ),
                            wires: wires.clone(),
                        });
                        let alt = orig.clone();
                        push_constraint_group(
                            &mut orig_constraints,
                            &mut alt_constraints,
                            &mut constraint_groups,
                            &mut global_groups,
                            wires,
                            orig,
                            alt,
                        );
                    }
                    None => push_unsupported_issue(
                        &mut unsupported_issues,
                        &mut dependency_edges,
                        opcode_index,
                        if callee_proved {
                            "Call with no outputs".to_owned()
                        } else {
                            format!(
                                "Call to ACIR function {} whose determinism is not established",
                                id.as_usize()
                            )
                        },
                        opcode_wires(opcode),
                    ),
                }
            }
        }
    }
    let unsupported_reasons = unsupported_issues
        .iter()
        .map(|issue| issue.reason.clone())
        .collect();
    let abstracted_reasons = abstracted_issues
        .iter()
        .map(|issue| issue.reason.clone())
        .collect();
    let opcode_index = OpcodeIndex::new(circuit);
    let fixed_known_signals = infer_fixed_known_signals(circuit, &input_indices, &opcode_index);
    let constant_signals = infer_constant_signals(circuit, &opcode_index);

    AcirModel {
        n_wires: next_aux_wire,
        input_indices,
        orig_constraints,
        alt_constraints,
        report_memory_constraints: report_memory.constraints_per_copy,
        unsupported_reasons,
        abstracted_reasons,
        fixed_known_signals,
        constant_signals,
        witness_wire_limit,
        constraint_groups,
        global_groups,
        unsupported_issues,
        abstracted_issues,
        dependency_edges,
        opcode_index,
        wire_index: std::sync::OnceLock::new(),
    }
}

fn push_constraint_group(
    orig_constraints: &mut Vec<Constraint>,
    alt_constraints: &mut Vec<Constraint>,
    constraint_groups: &mut Vec<ConstraintGroup>,
    global_groups: &mut Vec<ConstraintGroup>,
    mut wires: Vec<usize>,
    orig: Vec<Constraint>,
    alt: Vec<Constraint>,
) {
    // ACIR opcodes can expand to several constraints, especially
    // RANGE/AND/XOR with decomposition wires. We keep them as an indivisible
    // group so slicing cannot keep the public-facing wire and drop its aux bits.
    let orig_start = orig_constraints.len();
    let alt_start = alt_constraints.len();
    orig_constraints.extend(orig);
    alt_constraints.extend(alt);

    if orig_constraints.len() == orig_start && alt_constraints.len() == alt_start {
        return;
    }

    wires.sort_unstable();
    wires.dedup();
    let group = ConstraintGroup {
        wires,
        orig_range: orig_start..orig_constraints.len(),
        alt_range: alt_start..alt_constraints.len(),
    };
    // A constraint over no wire at all (only the constant term) cannot be
    // reached by any cone, so it goes to the always-included set rather than
    // being silently unreachable.
    if group.wires.is_empty() {
        global_groups.push(group);
    } else {
        constraint_groups.push(group);
    }
}

fn push_unsupported_issue(
    unsupported_issues: &mut Vec<UnsupportedIssue>,
    dependency_edges: &mut Vec<Vec<usize>>,
    opcode_index: usize,
    reason: String,
    wires: Vec<usize>,
) {
    push_dependency_edge(dependency_edges, wires.clone());
    unsupported_issues.push(UnsupportedIssue {
        index: opcode_index,
        reason: format!("opcode {opcode_index}: {reason}"),
        wires,
    });
}

fn push_dependency_edge(dependency_edges: &mut Vec<Vec<usize>>, mut wires: Vec<usize>) {
    wires.sort_unstable();
    wires.dedup();
    if !wires.is_empty() {
        dependency_edges.push(wires);
    }
}
