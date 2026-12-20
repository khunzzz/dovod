//! Compact rank certificates over actual ACIR rows. A proof names a
//! subsystem, never a computed rank, a column permutation or a conclusion.
use super::*;
use crate::translate::rank_by_last_use;

pub(super) const BUDGET: usize = 4_000_000;
pub(super) type Ranges = Vec<(usize, usize)>;

// Half-open intervals of original ACIR opcode indices, excluding gaps.
fn ranges(ids: &[usize]) -> Ranges {
    ids.chunk_by(|a, b| *a + 1 == *b)
        .map(|part| (part[0], part[part.len() - 1] + 1))
        .collect()
}

/// Reconstruct exactly the requested homogeneous subsystem. Dropping rows
/// enlarges its kernel. A coordinate proved zero is therefore also zero
/// for every difference of two full ACIR solutions agreeing on the prefix.
pub(super) fn check(
    c: &Circuit<F>,
    known: &Known,
    intervals: &[(usize, usize)],
    fuel: &mut RankBudget,
    trace: Option<&Trace>,
) -> Result<Vec<Witness>> {
    ensure!(
        !intervals.is_empty()
            && intervals
                .iter()
                .all(|&(a, b)| a < b && b <= c.opcodes.len())
            && intervals.windows(2).all(|p| p[0].1 < p[1].0),
        "invalid sparse rank intervals"
    );
    let mut rows = Vec::new();
    for id in intervals.iter().flat_map(|&(a, b)| a..b) {
        let Opcode::AssertZero(e) = c
            .opcodes
            .get(id)
            .ok_or_else(|| eyre!("missing sparse rank row"))?
        else {
            bail!("expected an affine residual");
        };
        fuel.remaining = fuel
            .remaining
            .saturating_sub(1 + e.linear_combinations.len() + e.mul_terms.len());
        ensure!(fuel.remaining > 0, "sparse rank budget exhausted");
        let row =
            residual(c, id, known).ok_or_else(|| eyre!("unresolved product in sparse rank row"))?;
        ensure!(!row.is_empty(), "empty sparse rank row");
        rows.push((
            id,
            row.into_iter().map(|(w, k)| (signal_for(w), k)).collect(),
        ));
    }
    let fixed = rank_by_last_use(&rows, fuel).ok_or_else(|| eyre!("sparse rank limit exceeded"))?;
    ensure!(!fixed.is_empty(), "no fixed sparse rank coordinates");
    if let Some(t) = trace {
        t.log(
            4,
            "sparse-rank",
            format_args!("{} ACIR rows => {} equal wires", rows.len(), fixed.len()),
        );
    }
    Ok(fixed
        .into_iter()
        .map(|signal| Witness((signal - 1) as u32))
        .collect())
}

/// Discover components using only currently affine residuals. The checker
/// does not depend on completeness of the incidence index or this traversal.
pub(super) fn find(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    known: &Known,
    fuel: &mut RankBudget,
) -> Vec<(Ranges, Vec<Witness>)> {
    let mut seen = vec![false; c.opcodes.len()];
    let mut visited = BTreeSet::new();
    let mut blocks = Vec::new();
    for seed in 0..c.opcodes.len() {
        if seen[seed] {
            continue;
        }
        let mut stack = vec![seed];
        let mut ids = Vec::new();
        while let Some(id) = stack.pop() {
            if std::mem::replace(&mut seen[id], true) {
                continue;
            }
            let Opcode::AssertZero(e) = &c.opcodes[id] else {
                continue;
            };
            fuel.remaining = fuel
                .remaining
                .saturating_sub(1 + e.linear_combinations.len() + e.mul_terms.len());
            if fuel.remaining == 0 {
                return blocks;
            }
            let Some(row) = residual(c, id, known) else {
                continue;
            };
            if row.is_empty() {
                continue;
            }
            ids.push(id);
            for (w, _) in row {
                if visited.insert(w) {
                    let sites = index.sites(signal_for(w));
                    fuel.remaining = fuel.remaining.saturating_sub(sites.len());
                    if fuel.remaining == 0 {
                        return blocks;
                    }
                    stack.extend_from_slice(sites);
                }
            }
        }
        if ids.len() > combination::MAX_SOURCES {
            ids.sort_unstable();
            let intervals = ranges(&ids);
            if let Ok(wires) = check(c, known, &intervals, fuel, None) {
                blocks.push((intervals, wires));
            }
        }
    }
    blocks
}
