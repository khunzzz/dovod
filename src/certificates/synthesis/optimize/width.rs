//! Vertex separation on the primal graph of selected original equations.
//! A clique joins the variables appearing anywhere in the same equation.
use super::{Budget, Problem};
use color_eyre::eyre::Result;

pub(super) fn layout(
    problem: &Problem,
    rows: usize,
    budget: &mut Budget,
) -> Result<(u32, Vec<u32>)> {
    let names = &problem.statement.witnesses;
    let mut adj = vec![0usize; names.len()];
    for (g, row) in problem.generators.iter().enumerate() {
        if rows & (1 << g) == 0 {
            continue;
        }
        let mut clique = 0;
        for m in row.keys() {
            for (i, &e) in m.iter().enumerate() {
                if e != 0 {
                    clique |= 1 << i;
                }
            }
        }
        for (i, edges) in adj.iter_mut().enumerate() {
            if clique & (1 << i) != 0 {
                *edges |= clique ^ (1 << i);
            }
        }
    }
    let end = 1usize << names.len();
    budget.charge(end * names.len())?;
    let mut dp = vec![0u32; end];
    let mut last = vec![0; end];
    for mask in 1..end {
        // The current boundary depends on the set, not its order.
        let mut best = u32::MAX;
        let mut boundary = 0;
        for (i, edges) in adj.iter().enumerate() {
            if mask & (1 << i) == 0 {
                continue;
            }
            boundary += u32::from(edges & !mask != 0);
            let prev = dp[mask ^ (1 << i)];
            if prev < best {
                best = prev;
                last[mask] = i;
            }
        }
        dp[mask] = best.max(boundary);
    }
    let mut order = Vec::new();
    let mut mask = end - 1;
    while mask != 0 {
        let i = last[mask];
        order.push(names[i]);
        mask ^= 1 << i;
    }
    order.reverse();
    Ok((dp[end - 1], order))
}
