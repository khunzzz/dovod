//! For two solutions agreeing on the determined wires, subtraction of each
//! affine constraint gives a homogeneous row on their differences. A zero
//! row tail after elimination proves equality of that pivot, not its value.
use super::{OpcodeIndex, Uniqueness, signal_for};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode},
};
use std::collections::{BTreeMap, BTreeSet};

type Row = BTreeMap<usize, F>;

fn add(row: &mut Row, wire: usize, k: F) {
    let entry = row.entry(wire).or_insert(F::zero());
    *entry += k;
    if entry.is_zero() {
        row.remove(&wire);
    }
}

// Reduce from high to low pivot. In back substitution, a missing pivot is
// free: retain it even if lower pivots can still be eliminated.
fn reduce(mut row: Row, basis: &BTreeMap<usize, Row>, back: bool, fuel: &mut usize) -> Option<Row> {
    let mut free = Row::new();
    while let Some((wire, k)) = row.pop_last() {
        let Some(tail) = basis.get(&wire) else {
            if !back {
                row.insert(wire, k);
                return Some(row);
            }
            free.insert(wire, k);
            continue;
        };
        *fuel = fuel.checked_sub(1 + tail.len())?;
        for (&w, &v) in tail {
            add(&mut row, w, -k * v);
        }
        if row.len() + free.len() > 512 {
            return None;
        }
    }
    Some(free)
}

fn eliminate(rows: Vec<Row>, fuel: &mut usize) -> Option<Vec<usize>> {
    let mut basis = BTreeMap::new();
    for row in rows {
        let mut row = reduce(row, &basis, false, fuel)?;
        if let Some((pivot, k)) = row.pop_last() {
            if !row.is_empty() && k != F::one() {
                let inv = k.inverse();
                for v in row.values_mut() {
                    *v = *v * inv;
                }
            }
            basis.insert(pivot, row);
        }
    }
    let mut fixed = Vec::new();
    for pivot in basis.keys().copied().collect::<Vec<_>>() {
        let tail = basis.remove(&pivot)?;
        let reduced = reduce(tail, &basis, true, fuel)?;
        if reduced.is_empty() {
            fixed.push(pivot);
        }
        basis.insert(pivot, reduced);
    }
    Some(fixed)
}

/// Only visit components touched since the last local closure. Known wires
/// separate components. A skipped row is a relaxation; aborting a component
/// never commits partial pivots. Account for incidence scans as well as fill.
pub(super) fn solve(
    state: &mut Uniqueness,
    circuit: &Circuit<F>,
    index: &OpcodeIndex,
    dirty: &mut BTreeSet<usize>,
    fuel: &mut usize,
) {
    let mut seen = BTreeSet::new();
    let mut wires = BTreeSet::new();
    while let Some(seed) = dirty.pop_first() {
        if seen.contains(&seed) {
            continue;
        }
        let mut stack = vec![seed];
        let mut rows = Vec::new();
        while let Some(id) = stack.pop() {
            if !seen.insert(id) {
                continue;
            }
            let Opcode::AssertZero(e) = &circuit.opcodes[id] else {
                continue;
            };
            if !e.mul_terms.is_empty() || e.linear_combinations.len() > 512 {
                continue;
            }
            *fuel = fuel.saturating_sub(1 + e.linear_combinations.len());
            if *fuel == 0 {
                return;
            }
            let mut row = Row::new();
            for &(k, w) in &e.linear_combinations {
                let wire = signal_for(w);
                if !state.is_determined(wire) {
                    add(&mut row, wire, k);
                }
            }
            for &wire in row.keys() {
                if wires.insert(wire) {
                    let sites = index.sites(wire);
                    *fuel = fuel.saturating_sub(sites.len());
                    if *fuel == 0 {
                        return;
                    }
                    stack.extend_from_slice(sites);
                }
            }
            if !row.is_empty() {
                rows.push(row);
            }
        }
        if let Some(fixed) = eliminate(rows, fuel) {
            for wire in fixed {
                state.determine(wire);
            }
        }
    }
}
