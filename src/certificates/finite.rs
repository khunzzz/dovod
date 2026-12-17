//! Exact finite hitting sets. The caller owns the meaning of the ground set.
use color_eyre::eyre::{Result, ensure};

/// Minimum cardinality, then smallest mask. Return None for an empty edge.
/// A set misses a constraint iff its complement contains that constraint.
pub(super) fn minimum_cover(
    n: usize,
    edges: impl IntoIterator<Item = usize>,
) -> Result<Option<usize>> {
    ensure!(n <= 16, "exact cover requires at most 16 labels");
    let end = 1 << n;
    let mut contains = vec![false; end];
    for e in edges {
        ensure!(e < end, "edge outside universe");
        contains[e] = true;
    }
    for bit in 0..n {
        for mask in 0..end {
            if mask & (1 << bit) != 0 {
                contains[mask] |= contains[mask ^ (1 << bit)];
            }
        }
    }
    Ok((0..end)
        .filter(|&m| !contains[(end - 1) ^ m])
        .min_by_key(|m| m.count_ones()))
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn all_hypergraphs_on_three_labels() {
        for graph in 0..256 {
            let edges = (0..8).filter(|e| graph & (1 << e) != 0);
            let want = (0usize..8)
                .filter(|m| edges.clone().all(|e| e & m != 0))
                .min_by_key(|m| m.count_ones());
            assert_eq!(minimum_cover(3, edges).unwrap(), want);
        }
    }
}
