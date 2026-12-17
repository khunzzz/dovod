use super::{Result, Value, ensure, json};
use num_bigint::BigUint;
use std::collections::BTreeSet;

pub(super) fn product(sides: &[u16], points: &[Vec<u16>]) -> Result<Value> {
    ensure!(
        (1..=128).contains(&sides.len())
            && !sides.contains(&0)
            && sides.iter().map(|&x| usize::from(x)).sum::<usize>() <= 4096,
        "expected 1..128 positive sides with sum <=4096"
    );
    ensure!(
        points.len() <= 256 && points.iter().collect::<BTreeSet<_>>().len() == points.len(),
        "expected <=256 distinct points"
    );
    ensure!(
        points
            .iter()
            .all(|p| p.len() == sides.len() && p.iter().zip(sides).all(|(a, b)| a < b)),
        "point outside product"
    );
    // Sliding convolution by 1+x+...+x^(side-1). Products of chains are Sperner.
    let mut ranks = vec![BigUint::from(1u8)];
    for &s in sides {
        let s = usize::from(s);
        let mut sum = BigUint::default();
        ranks = (0..ranks.len() + s - 1)
            .map(|i| {
                if i < ranks.len() {
                    sum += &ranks[i];
                }
                if i >= s {
                    sum -= &ranks[i - s];
                }
                sum.clone()
            })
            .collect();
    }
    let middle = ranks.len() / 2;
    let induced = decompose(points.len(), |i, j| {
        points[i].iter().zip(&points[j]).all(|(a, b)| a <= b)
    });
    Ok(json!({
        "width": ranks[middle].to_string(),
        "middle_rank": middle,
        "rank_sizes": ranks.iter().map(ToString::to_string).collect::<Vec<_>>(),
        "induced": induced
    }))
}

// Bipartite transitive closure. Unmatched right vertices start the chains.
fn augment(i: usize, edges: &[Vec<usize>], seen: &mut [bool], prev: &mut [Option<usize>]) -> bool {
    for &j in &edges[i] {
        if seen[j] {
            continue;
        }
        seen[j] = true;
        if prev[j].is_none_or(|k| augment(k, edges, seen, prev)) {
            prev[j] = Some(i);
            return true;
        }
    }
    false
}

pub(super) fn decompose(n: usize, le: impl Fn(usize, usize) -> bool) -> Value {
    let edges: Vec<Vec<_>> = (0..n)
        .map(|i| (0..n).filter(|&j| i != j && le(i, j)).collect())
        .collect();
    let mut prev = vec![None; n];
    for i in 0..n {
        augment(i, &edges, &mut vec![false; n], &mut prev);
    }
    let mut next = vec![None; n];
    for (j, &i) in prev.iter().enumerate() {
        if let Some(i) = i {
            next[i] = Some(j);
        }
    }
    let chains: Vec<Vec<_>> = (0..n)
        .filter(|&i| prev[i].is_none())
        .map(|i| std::iter::successors(Some(i), |&k| next[k]).collect())
        .collect();
    // Alternating reachability from unmatched left vertices recovers a dual witness.
    let mut left: Vec<_> = next.iter().map(Option::is_none).collect();
    let mut right = vec![false; n];
    let mut stack: Vec<_> = (0..n).filter(|&i| left[i]).collect();
    while let Some(i) = stack.pop() {
        for &j in &edges[i] {
            right[j] = true;
            if let Some(k) = prev[j]
                && !left[k]
            {
                left[k] = true;
                stack.push(k);
            }
        }
    }
    let antichain: Vec<_> = (0..n).filter(|&i| left[i] && !right[i]).collect();
    debug_assert_eq!(chains.len(), antichain.len());
    json!({"width":chains.len(),"chains":chains,"antichain":antichain})
}
