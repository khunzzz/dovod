//! Translation of `MemoryOp` reads/writes over an initialized block, using a
//! boolean one-hot selector vector tied to the dynamic index.

use std::collections::{BTreeSet, HashMap};

use crate::model::{Constraint, ProductTerm, Term};
use acir::{
    circuit::opcodes::{BlockId, MemOp, MemOpKind},
    native_types::Witness,
};
use num_bigint::BigUint;
use num_traits::{One, Zero};

use super::TranslatedGroup;
use super::ir::{boolean_wire_constraint, neg_mod_coeff, signal_for, var_name};

/// Report-only connectivity. Never used to build a solver query.
/// With fixed inputs removed, one access connects all non-fixed cells.
/// Future accesses need only one representative of that component.
#[derive(Default)]
pub(super) struct ReportMemory {
    linked: HashMap<BlockId, Option<usize>>,
    pub(super) constraints_per_copy: usize,
}

impl ReportMemory {
    pub(super) fn reset(&mut self, id: BlockId) {
        self.linked.remove(&id);
    }

    pub(super) fn access(
        &mut self,
        id: BlockId,
        op: &MemOp,
        cells: &[usize],
        next: &mut usize,
        inputs: &BTreeSet<usize>,
    ) -> Vec<usize> {
        let mut edge = vec![signal_for(op.index), signal_for(op.value)];
        match self.linked.get(&id) {
            Some(previous) => edge.extend(previous),
            None => {
                edge.extend_from_slice(cells);
                // If all cells are fixed, independent reads share no bridge.
                self.linked
                    .insert(id, cells.iter().copied().find(|w| !inputs.contains(w)));
            }
        }
        let n = cells.len();
        // n Boolean selectors, a one-hot sum and the index equation.
        *next += n;
        self.constraints_per_copy += n + 2;
        match op.operation {
            MemOpKind::Read => self.constraints_per_copy += 1,
            MemOpKind::Write => {
                // All updated cells are fresh and incident to this write.
                self.linked.insert(id, Some(*next));
                edge.push(*next);
                *next += n;
                self.constraints_per_copy += n;
            }
        }
        edge
    }
}

pub(super) fn memory_constraint_group(
    block_id: BlockId,
    op: &MemOp,
    memory_blocks: &mut HashMap<BlockId, Vec<usize>>,
    next_aux_wire: &mut usize,
    input_indices: &BTreeSet<usize>,
) -> TranslatedGroup {
    let cells = memory_blocks
        .get(&block_id)
        .cloned()
        .ok_or_else(|| format!("MemoryOp references uninitialized block {block_id}"))?;
    if cells.is_empty() {
        return Err(format!("MemoryOp references empty block {block_id}"));
    }

    let selectors = allocate_memory_aux_wires(cells.len(), next_aux_wire);
    let new_cells = if matches!(op.operation, MemOpKind::Write) {
        allocate_memory_aux_wires(cells.len(), next_aux_wire)
    } else {
        Vec::new()
    };

    let orig = memory_op_constraints(op, &cells, &selectors, &new_cells, false, input_indices);
    let alt = memory_op_constraints(op, &cells, &selectors, &new_cells, true, input_indices);

    let mut wires = vec![signal_for(op.index), signal_for(op.value)];
    wires.extend(cells.iter().copied());
    wires.extend(selectors.iter().copied());
    wires.extend(new_cells.iter().copied());

    if matches!(op.operation, MemOpKind::Write) {
        memory_blocks.insert(block_id, new_cells);
    }

    Ok((wires, orig, alt))
}

fn allocate_memory_aux_wires(len: usize, next_aux_wire: &mut usize) -> Vec<usize> {
    let start = *next_aux_wire;
    *next_aux_wire += len;
    (start..start + len).collect()
}

fn memory_op_constraints(
    op: &MemOp,
    cells: &[usize],
    selectors: &[usize],
    new_cells: &[usize],
    is_alt: bool,
    input_indices: &BTreeSet<usize>,
) -> Vec<Constraint> {
    let mut constraints = memory_selector_constraints(op.index, selectors, is_alt, input_indices);
    match op.operation {
        MemOpKind::Read => {
            constraints.push(memory_read_constraint(
                signal_for(op.value),
                cells,
                selectors,
                is_alt,
                input_indices,
            ));
        }
        MemOpKind::Write => {
            for ((&old_cell, &new_cell), &selector) in cells.iter().zip(new_cells).zip(selectors) {
                constraints.push(memory_write_constraint(
                    old_cell,
                    new_cell,
                    signal_for(op.value),
                    selector,
                    is_alt,
                    input_indices,
                ));
            }
        }
    }
    constraints
}

fn memory_selector_constraints(
    index: Witness,
    selectors: &[usize],
    is_alt: bool,
    input_indices: &BTreeSet<usize>,
) -> Vec<Constraint> {
    let mut constraints = Vec::with_capacity(selectors.len() + 2);
    for &selector in selectors {
        constraints.push(boolean_wire_constraint(selector, is_alt, input_indices));
    }

    let mut one_hot_terms = selectors
        .iter()
        .map(|&selector| Term {
            coeff: BigUint::one(),
            var: var_name(selector, is_alt, input_indices),
        })
        .collect::<Vec<_>>();
    one_hot_terms.push(Term {
        coeff: neg_mod_coeff(&BigUint::one()),
        var: var_name(0, is_alt, input_indices),
    });
    constraints.push(Constraint::Linear(one_hot_terms));

    let mut index_terms = vec![Term {
        coeff: BigUint::one(),
        var: var_name(signal_for(index), is_alt, input_indices),
    }];
    for (cell_index, &selector) in selectors.iter().enumerate() {
        let coeff = neg_mod_coeff(&BigUint::from(cell_index));
        if coeff.is_zero() {
            continue;
        }
        index_terms.push(Term {
            coeff,
            var: var_name(selector, is_alt, input_indices),
        });
    }
    constraints.push(Constraint::Linear(index_terms));

    constraints
}

fn memory_read_constraint(
    value: usize,
    cells: &[usize],
    selectors: &[usize],
    is_alt: bool,
    input_indices: &BTreeSet<usize>,
) -> Constraint {
    Constraint::NonLinear {
        lhs_terms: cells
            .iter()
            .zip(selectors)
            .map(|(&cell, &selector)| ProductTerm {
                coeff: BigUint::one(),
                var_a: var_name(cell, is_alt, input_indices),
                var_b: var_name(selector, is_alt, input_indices),
            })
            .collect(),
        rhs_terms: vec![Term {
            coeff: BigUint::one(),
            var: var_name(value, is_alt, input_indices),
        }],
    }
}

fn memory_write_constraint(
    old_cell: usize,
    new_cell: usize,
    value: usize,
    selector: usize,
    is_alt: bool,
    input_indices: &BTreeSet<usize>,
) -> Constraint {
    Constraint::NonLinear {
        lhs_terms: vec![
            ProductTerm {
                coeff: BigUint::one(),
                var_a: var_name(selector, is_alt, input_indices),
                var_b: var_name(value, is_alt, input_indices),
            },
            ProductTerm {
                coeff: neg_mod_coeff(&BigUint::one()),
                var_a: var_name(selector, is_alt, input_indices),
                var_b: var_name(old_cell, is_alt, input_indices),
            },
        ],
        rhs_terms: vec![
            Term {
                coeff: BigUint::one(),
                var: var_name(new_cell, is_alt, input_indices),
            },
            Term {
                coeff: neg_mod_coeff(&BigUint::one()),
                var: var_name(old_cell, is_alt, input_indices),
            },
        ],
    }
}
