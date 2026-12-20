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

fn eliminate(
    rows: impl IntoIterator<Item = Row>,
    fuel: &mut usize,
    columns: Option<usize>,
) -> Option<Vec<usize>> {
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
    // Every column is a pivot. There is no free direction to substitute.
    if columns == Some(basis.len()) {
        return Some(basis.into_keys().collect());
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

/// A separate, bounded trial leaves all previous ACIR-order reductions
/// available, including when a smaller frontier actually costs more.
pub(crate) struct RankBudget {
    pub(crate) remaining: usize,
    trial: usize,
}

impl RankBudget {
    pub(crate) fn new(remaining: usize) -> Self {
        Self {
            remaining,
            trial: 2_000_000,
        }
    }
}

// The number of columns straddling a cut is an upper bound on the number
// of previously seen variables that can still occur during forward reduction.
// At the next row we must also include any newly introduced variables.
fn profile(rows: &[&Row]) -> (BTreeMap<usize, usize>, usize) {
    let mut last = BTreeMap::new();
    let mut starts = vec![0usize; rows.len()];
    for (i, row) in rows.iter().enumerate() {
        for &wire in row.keys() {
            if last.insert(wire, i).is_none() {
                starts[i] += 1;
            }
        }
    }
    let mut ends = vec![0usize; rows.len()];
    for &i in last.values() {
        ends[i] += 1;
    }
    let (mut live, mut peak) = (0, 0);
    for (start, end) in starts.into_iter().zip(ends) {
        live += start;
        peak = peak.max(live);
        live -= end;
    }
    (last, peak)
}

// Traverse the bipartite graph, never constructing a clique for a long
// equation or a list of all pairs of equations sharing a popular column.
fn breadth_first<'a>(rows: &[&'a Row]) -> Vec<&'a Row> {
    let mut sites = BTreeMap::<usize, Vec<usize>>::new();
    for (i, row) in rows.iter().enumerate() {
        for &wire in row.keys() {
            sites.entry(wire).or_default().push(i);
        }
    }
    let mut seen = vec![false; rows.len()];
    let mut result = Vec::with_capacity(rows.len());
    let mut queue = std::collections::VecDeque::new();
    while let Some(&seed) = sites.keys().next() {
        queue.push_back(seed);
        while let Some(wire) = queue.pop_front() {
            let Some(mut neighbors) = sites.remove(&wire) else {
                continue;
            };
            neighbors.retain(|&i| !seen[i]);
            neighbors.sort_unstable_by(|&a, &b| rows[a].keys().cmp(rows[b].keys()));
            for i in neighbors {
                seen[i] = true;
                result.push(rows[i]);
                queue.extend(rows[i].keys().copied());
            }
        }
    }
    // Zero rows impose no condition, but retain them for a true permutation.
    result.extend(
        rows.iter()
            .enumerate()
            .filter_map(|(i, r)| (!seen[i]).then_some(*r)),
    );
    result
}

// ACIR often gives related auxiliary wires consecutive numbers. When the
// labels carry no such information, try reverse breadth-first order.
fn narrow<'a>(rows: &[&'a Row], peak: usize) -> Option<(Vec<&'a Row>, BTreeMap<usize, usize>)> {
    let mut sorted = rows.to_vec();
    sorted.sort_unstable_by(|a, b| a.keys().rev().cmp(b.keys().rev()));
    let (last, width) = profile(&sorted);
    if width <= 64 && width <= peak / 2 {
        return Some((sorted, last));
    }
    let mut reverse = breadth_first(rows);
    reverse.reverse();
    let (other, graph_width) = profile(&reverse);
    if graph_width < width && graph_width <= peak / 2 {
        Some((reverse, other))
    } else if width <= peak / 2 {
        Some((sorted, last))
    } else {
        None
    }
}

pub(crate) fn rank_by_last_use(
    rows: &[(usize, Row)],
    budget: &mut RankBudget,
) -> Option<Vec<usize>> {
    let cost = rows.iter().map(|(_, row)| 1 + row.len()).sum::<usize>();
    budget.remaining = budget.remaining.saturating_sub(cost);
    if budget.remaining == 0 {
        return None;
    }
    let mut sorted = rows.iter().collect::<Vec<_>>();
    sorted.sort_unstable_by_key(|(id, _)| *id);
    let ordered: Vec<_> = sorted.into_iter().map(|(_, row)| row).collect();
    let (last, peak) = profile(&ordered);
    if peak > 64 && rows.len() > 64 && budget.trial != 0 {
        budget.trial = budget.trial.saturating_sub(cost);
        if budget.trial != 0
            && let Some((candidate, other)) = narrow(&ordered, peak)
        {
            if let Some(fixed) = ranked(candidate, other, &mut budget.trial) {
                return Some(fixed);
            }
            // Discard all partial pivots. Never let a failed trial consume
            // the budget for the original order or restart on later blocks.
            budget.trial = 0;
        }
    }
    ranked(ordered, last, &mut budget.remaining)
}

/// Use the earliest expiring column as the next pivot. A tail only
/// mentions columns whose last use is at least as late as the pivot's.
/// Consequently reducing a later row cannot reintroduce an expired column.
fn ranked(
    ordered: Vec<&Row>,
    last: BTreeMap<usize, usize>,
    fuel: &mut usize,
) -> Option<Vec<usize>> {
    let mut columns = last.into_iter().collect::<Vec<_>>();
    columns.sort_unstable_by_key(|&(wire, id)| (std::cmp::Reverse(id), wire));
    let remap = columns
        .iter()
        .enumerate()
        .map(|(i, &(w, _))| (w, i))
        .collect::<BTreeMap<_, _>>();
    let relabelled = ordered
        .into_iter()
        .map(|row| row.iter().map(|(w, k)| (remap[w], *k)).collect());
    let fixed = eliminate(relabelled, fuel, Some(columns.len()))?;
    Some(fixed.into_iter().map(|i| columns[i].0).collect())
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
    order_fuel: &mut RankBudget,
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
            if !state.affine_difference(e) {
                continue;
            }
            *fuel = fuel.saturating_sub(1 + e.linear_combinations.len() + e.mul_terms.len());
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
                rows.push((id, row));
            }
        }
        // Preserve the original elimination budget for small components
        // and for fallback if the alternative ordering cannot finish.
        let ordered = if rows.len() > 64 && order_fuel.remaining > 0 {
            rank_by_last_use(&rows, order_fuel)
        } else {
            None
        };
        if let Some(fixed) =
            ordered.or_else(|| eliminate(rows.into_iter().map(|(_, row)| row), fuel, None))
        {
            for wire in fixed {
                state.determine(wire);
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // All minors have absolute value <= 6. Their exact integer zeros
    // are therefore exactly the same as over the ACIR scalar field.
    fn rank(m: [[i32; 3]; 3]) -> usize {
        let [[a, b, c], [d, e, f], [g, h, i]] = m;
        if a * (e * i - h * f) - b * (d * i - g * f) + c * (d * h - g * e) != 0 {
            return 3;
        }
        for r in 0..3 {
            for j in 0..3 {
                let s = (r + 1) % 3;
                let k = (j + 1) % 3;
                if m[r][j] * m[s][k] != m[r][k] * m[s][j] {
                    return 2;
                }
            }
        }
        usize::from(m.iter().flatten().any(|&v| v != 0))
    }

    #[test]
    fn last_use_matches_all_signed_three_by_three_minors() {
        let wires = [1_000_001, 1, 77];
        for mut code in 0..3i32.pow(9) {
            let input = code;
            let mut rows = Vec::new();
            let mut m = [[0; 3]; 3];
            for (i, id) in [9, 3, 7].into_iter().enumerate() {
                let mut row = Row::new();
                for (j, &w) in wires.iter().enumerate() {
                    let k = code % 3 - 1;
                    code /= 3;
                    m[i][j] = k;
                    if k != 0 {
                        row.insert(w, if k == 1 { F::one() } else { -F::one() });
                    }
                }
                rows.push((id, row));
            }
            let got = rank_by_last_use(&rows, &mut RankBudget::new(1000)).unwrap();
            for (j, &wire) in wires.iter().enumerate() {
                let mut without = m;
                for row in &mut without {
                    row[j] = 0;
                }
                assert_eq!(
                    got.contains(&wire),
                    rank(without) < rank(m),
                    "case {input} column {j}"
                );
            }
        }
    }

    #[test]
    fn last_use_does_not_commit_partial_elimination() {
        let rows = vec![
            (0, Row::from([(1, F::one()), (2, F::one())])),
            (1, Row::from([(1, F::one()), (2, -F::one())])),
        ];
        for fuel in [0, 5, 7] {
            let mut left = RankBudget::new(fuel);
            assert!(rank_by_last_use(&rows, &mut left).is_none());
        }
        assert_eq!(
            rank_by_last_use(&rows, &mut RankBudget::new(20))
                .unwrap()
                .len(),
            2
        );
    }

    #[test]
    fn frontier_preserves_every_row_and_only_proves_fixed_coordinates() {
        // a0 = b0 + c0 = 0. For every i, a[i+1] = a[i] - (b[i] + c[i])
        // and b[i+1] + c[i+1] = a[i]. All a's vanish by induction, while
        // each pair (b,c) admits a private, arbitrary offset (+t,-t).
        let one = F::one();
        let mut rows = vec![Row::from([(0, one)]), Row::from([(1, one), (2, one)])];
        for i in (0..3 * 127).step_by(3) {
            rows.push(Row::from([
                (i, -one),
                (i + 1, one),
                (i + 2, one),
                (i + 3, one),
            ]));
            rows.push(Row::from([(i, -one), (i + 4, one), (i + 5, one)]));
        }
        // Duplicate support, an explicit zero row and a disconnected pair.
        rows.push(rows[1].clone());
        rows.push(Row::new());
        rows.push(Row::from([(900, one), (901, one)]));
        let expected = (0..384).step_by(3).collect::<BTreeSet<_>>();
        for stride in [1, 2, 19, 51, 101] {
            let input: Vec<_> = (0..rows.len())
                .map(|i| (i, rows[i * stride % rows.len()].clone()))
                .collect();
            let refs: Vec<_> = input.iter().map(|(_, r)| r).collect();
            let reordered = breadth_first(&refs);
            let positions = |rs: &[&Row]| {
                let mut ids = rs
                    .iter()
                    .map(|r| std::ptr::from_ref(*r))
                    .collect::<Vec<_>>();
                ids.sort_unstable();
                ids
            };
            assert_eq!(positions(&refs), positions(&reordered));
            assert!(profile(&reordered).1 <= 6);
            if stride == 2 {
                assert!(profile(&refs).1 > 64);
            }
            for trial in [0, 1_000_000] {
                let result = rank_by_last_use(
                    &input,
                    &mut RankBudget {
                        remaining: 1_000_000,
                        trial,
                    },
                )
                .unwrap();
                assert_eq!(result.into_iter().collect::<BTreeSet<_>>(), expected);
            }
        }
    }

    #[test]
    fn frontier_uses_graph_when_numbers_do_not_follow_equations() {
        let n = 509;
        // A path with a free common offset and a permutation of both axes.
        let wire = |i| (i * 197) % n;
        let mut rows: Vec<_> = (0..n - 1)
            .map(|i| {
                let k = (i * 83) % (n - 1);
                (
                    i,
                    Row::from([(wire(k), F::one()), (wire(k + 1), -F::one())]),
                )
            })
            .collect();
        let refs: Vec<_> = rows.iter().map(|(_, r)| r).collect();
        let peak = profile(&refs).1;
        assert!(peak > 64);
        let mut by_number = refs.clone();
        by_number.sort_unstable_by(|a, b| a.keys().rev().cmp(b.keys().rev()));
        assert!(profile(&by_number).1 > 64);
        let (candidate, _) = narrow(&refs, peak).unwrap();
        assert_eq!(profile(&candidate).1, 2);
        let free = rank_by_last_use(&rows, &mut RankBudget::new(100_000)).unwrap();
        assert!(free.is_empty());
        rows.push((n, Row::from([(wire(0), F::one())])));
        let fixed = rank_by_last_use(&rows, &mut RankBudget::new(100_000)).unwrap();
        assert_eq!(fixed.len(), n);
    }

    #[test]
    fn frontier_reduces_fill_with_the_same_budget() {
        // Permute the rows of an invertible cyclic recurrence. With
        // diagonal 8 every constant vector is in the kernel instead.
        let n = 1024;
        for diagonal in [9u32, 8] {
            let rows = (0..n)
                .map(|i| {
                    let k = (i * 193) % n;
                    let mut r = Row::from([(k, F::from(diagonal))]);
                    for j in 1..9 {
                        r.insert((k + n - j) % n, -F::one());
                    }
                    (i, r)
                })
                .collect::<Vec<_>>();
            let run =
                |remaining, trial| rank_by_last_use(&rows, &mut RankBudget { remaining, trial });
            // Both strategies get the same total number of units. The trial
            // also pays a second structural scan. If both run out, no pivot
            // may escape, even for the full-rank system.
            let cap = if diagonal == 9 { 103_000 } else { 119_000 };
            let setup = rows.iter().map(|(_, row)| row.len() + 1).sum::<usize>();
            let answer = run(setup + 1, cap - setup - 1).unwrap();
            assert_eq!(answer.len(), if diagonal == 9 { n } else { 0 });
            assert!(run(cap, 0).is_none());
            assert!(run(setup + 1, setup + 1).is_none());
            let mut fallback = RankBudget {
                remaining: 200_000,
                trial: setup + 1,
            };
            assert_eq!(
                rank_by_last_use(&rows, &mut fallback).unwrap().len(),
                answer.len()
            );
            assert_eq!(fallback.trial, 0);
        }
    }
}
