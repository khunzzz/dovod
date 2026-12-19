//! Explicit coverage problems. The star specialization also packs dependency IDs.
//! This code never classifies ACIR or validates a proof.
mod budgets;
mod flow;
use color_eyre::eyre::{Result, bail, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

type Chain = Vec<(u64, i32)>;
type Arm = Vec<(u64, u8)>;
#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Request {
    Bounds { n: u64, k: u64, s: u64, d: u64 },
    Profiles { blocks: u32, q: u64 },
    Cover { budget: u8, arms: Vec<Arm> },
    Minimum { arms: Vec<Arm> },
}
fn size(m: u64) -> i32 {
    m.count_ones() as i32
}
fn bits(mut m: u64) -> impl Iterator<Item = u64> {
    std::iter::from_fn(move || {
        if m == 0 {
            return None;
        }
        let bit = m & m.wrapping_neg();
        m ^= bit;
        Some(bit)
    })
}
fn nested(c: &Chain) -> bool {
    c.windows(2).all(|w| w[0].0 & !w[1].0 == 0)
}

// Eliminate a leaf: its parent must pay for the part outside each old quota.
fn eliminate(arm: &Arm) -> Option<Vec<Chain>> {
    let mut levels = vec![Chain::new()];
    for &(edge, budget) in arm.iter().rev() {
        let mut next = Chain::new();
        for &(old, d) in levels.last()?.iter().rev().chain([&(0u64, 0)]) {
            let set = edge & !old;
            let need = size(set) + d - i32::from(budget);
            if need > size(set) {
                return None;
            }
            if need > 0 {
                next.push((set, need));
            }
        }
        debug_assert!(nested(&next));
        levels.push(next);
    }
    levels.reverse();
    Some(levels)
}
fn fill(mut set: u64, chain: &Chain) -> u64 {
    for &(m, d) in chain {
        let need = (d - size(m & set)).max(0) as usize;
        for bit in bits(m & !set).take(need) {
            set |= bit;
        }
    }
    set
}
fn center(chains: [&Chain; 3], k: i32) -> Result<(Option<u64>, usize)> {
    let [a, b, c] = chains;
    // Two nested arms can be treated as one, even with a third arbitrary chain.
    for (x, y, z) in [(a, b, c), (a, c, b), (b, c, a)] {
        let mut merged: Chain = x.iter().chain(y).copied().collect();
        merged.sort_by_key(|v| size(v.0));
        if nested(&merged) {
            let mask = merged.iter().chain(z).fold(0, |s, r| s | r.0);
            return Ok((
                flow::select(mask, &merged, z, 0, k.min(size(mask)), mask, false),
                1,
            ));
        }
    }
    for (x, y, tail) in [(a, b, c), (a, c, b), (b, c, a)] {
        let u = x.iter().chain(y).fold(0, |s, r| s | r.0);
        let p = tail[0].0 & u;
        if !tail.iter().all(|(m, _)| m & u == p) {
            continue;
        }
        let min_p = tail
            .iter()
            .map(|&(m, d)| d - size(m & !u))
            .max()
            .unwrap_or(0)
            .max(0);
        let max_other = k - tail.iter().map(|r| r.1).max().unwrap_or(0);
        if max_other < 0 || min_p > size(p) {
            return Ok((None, 0));
        }
        let split = min_p + max_other;
        let cap = k.min(size(u));
        let mut calls = 0;
        for (lo, hi, maximize) in [(0, cap.min(split), true), (split, cap, false)] {
            if lo > hi {
                continue;
            }
            calls += 1;
            if let Some(s) = flow::select(u, x, y, lo, hi, p, maximize)
                && size(s & p) >= min_p
                && size(s & !p) <= max_other
            {
                let outside: Chain = tail
                    .iter()
                    .map(|&(m, d)| (m & !u, d - size(s & p)))
                    .collect();
                return Ok((Some(s | fill(0, &outside)), calls));
            }
        }
        return Ok((None, calls));
    }
    bail!("unsupported third chain: no constant intersection")
}
fn cover(budget: u8, arms: &[Arm]) -> Result<Value> {
    ensure!(
        (2..=3).contains(&arms.len()) && arms.iter().all(|a| (1..=32).contains(&a.len())),
        "need 2 or 3 paths with 1..32 edges"
    );
    ensure!(
        budget <= 64 && arms.iter().flatten().all(|&(_, k)| k <= 64),
        "budget exceeds 64"
    );
    let no = |n: usize| json!({"model":"P97F/cover","feasible":false,"flows":n});
    let Some(levels) = arms.iter().map(eliminate).collect::<Option<Vec<_>>>() else {
        return Ok(no(0));
    };
    let empty = Chain::new();
    let tail = levels.get(2).map_or(&empty, |c| &c[0]);
    let (root, calls) = center([&levels[0][0], &levels[1][0], tail], budget.into())?;
    let Some(root) = root else {
        return Ok(no(calls));
    };
    ensure!(size(root) <= budget.into(), "center budget invariant");
    let mut paths = vec![];
    for (arm, levels) in arms.iter().zip(levels) {
        let mut prev = root;
        let mut path = vec![];
        for (&(edge, k), local) in arm.iter().zip(levels.iter().skip(1)) {
            let child = fill(edge & !prev, local);
            ensure!(
                size(child) <= k.into() && edge & !(prev | child) == 0,
                "cover replay failed"
            );
            path.push(child);
            prev = child;
        }
        paths.push(path);
    }
    Ok(json!({"model":"P97F/cover","feasible":true,"center":root,"paths":paths,"flows":calls}))
}
// P97F star: for each demand S, the dictionary must contain >= |S|-k bits.
// Three single-edge arms always satisfy the constant-intersection condition.
pub(in crate::certificates) fn dictionary_mask(demands: &[u64], k: u8) -> Result<u64> {
    ensure!(
        (1..=3).contains(&demands.len()),
        "need one to three demands"
    );
    let mut chains: [Chain; 3] = Default::default();
    for (chain, &set) in chains.iter_mut().zip(demands) {
        let need = size(set) - i32::from(k);
        if need > 0 {
            chain.push((set, need));
        }
    }
    let mut result = demands.iter().fold(0, |m, s| m | s);
    let (mut lo, mut hi) = (0, size(result));
    while lo < hi {
        let mid = (lo + hi) / 2;
        if let Some(m) = center(chains.each_ref(), mid)?.0 {
            result = m;
            hi = mid;
        } else {
            lo = mid + 1;
        }
    }
    ensure!(
        size(result) == lo && demands.iter().all(|s| size(s & !result) <= i32::from(k)),
        "dictionary cover mismatch"
    );
    Ok(result)
}

// Feasibility is monotone in the shared center budget alone. The child
// budgets stay fixed. Report total circulation calls, not just the last one.
fn minimum(arms: &[Arm]) -> Result<Value> {
    let (mut low, mut high) = (0u8, 65u8);
    let mut calls = 0;
    let mut best = json!({"model":"P97F/cover","feasible":false});
    while low < high {
        let mid = (low + high) / 2;
        let r = cover(mid, arms)?;
        calls += r["flows"].as_u64().expect("internal flow counter");
        if r["feasible"] == true {
            best = r;
            high = mid;
        } else {
            low = mid + 1;
        }
    }
    if low <= 64 {
        best["minimum_budget"] = json!(low);
    }
    best["flows"] = json!(calls);
    Ok(best)
}
pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    match serde_json::from_slice(bytes)? {
        Request::Bounds { n, k, s, d } => budgets::bounds(n, k, s, d),
        Request::Profiles { blocks, q } => budgets::profiles(blocks, q),
        Request::Cover { budget, arms } => cover(budget, &arms),
        Request::Minimum { arms } => minimum(&arms),
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    // Direct enumeration of node choices, never using the quota transform.
    fn possible(prev: u64, rest: &[(u64, u8)]) -> bool {
        let Some((&(edge, k), tail)) = rest.split_first() else {
            return true;
        };
        (0..8u64).any(|m| {
            m.count_ones() <= u32::from(k) && (m | prev) & edge == edge && possible(m, tail)
        })
    }
    fn compare(k: u8, arms: &[Arm]) -> usize {
        let expected = (0..8u64)
            .any(|s| s.count_ones() <= k.into() && arms.iter().all(|arm| possible(s, arm)));
        let ans = cover(k, arms).unwrap();
        assert_eq!(ans["feasible"], expected, "{arms:?} {k}");
        if expected {
            let center = ans["center"].as_u64().unwrap();
            assert!(center.count_ones() <= k.into());
            let paths: Vec<Vec<u64>> = serde_json::from_value(ans["paths"].clone()).unwrap();
            assert_eq!(paths.len(), arms.len());
            for (a, row) in arms.iter().zip(paths) {
                let mut prev = center;
                assert_eq!(row.len(), a.len());
                for (&(edge, cap), m) in a.iter().zip(row) {
                    assert_eq!((prev | m) & edge, edge);
                    assert!(m.count_ones() <= cap.into());
                    prev = m;
                }
            }
        }
        ans["flows"].as_u64().unwrap() as usize
    }
    #[test]
    fn all_small_stars() {
        let mut twice = false;
        for a in 0..24 {
            for b in 0..24 {
                for c in 0..24 {
                    for k in 0..=3 {
                        let arms = [a, b, c].map(|i: u64| vec![(i % 8, (i / 8) as u8)]);
                        let calls = compare(k, &arms);
                        assert!(calls <= 2);
                        twice |= calls == 2;
                    }
                }
            }
        }
        assert!(twice);
    }
    #[test]
    fn paired_two_step_arms() {
        for a in 0..256 {
            for b in 0..256 {
                for k in 0..=3 {
                    let arms = [a, b].map(|i: u64| {
                        vec![
                            (i % 8, ((i >> 6) & 1) as u8),
                            ((i >> 3) % 8, ((i >> 7) & 1) as u8),
                        ]
                    });
                    assert!(compare(k, &arms) <= 1);
                }
            }
        }
    }
}

#[test]
fn shared_dictionary_is_minimal_on_four_bits() {
    for a in 0..16u64 {
        for b in a..16 {
            for c in b..16 {
                for k in 0..=4u8 {
                    let sets = [a, b, c];
                    let fits = |m: u64| sets.iter().all(|s| (s & !m).count_ones() <= u32::from(k));
                    let expected = (0..16u64)
                        .filter(|m| fits(*m))
                        .map(u64::count_ones)
                        .min()
                        .unwrap();
                    let got = dictionary_mask(&sets, k).unwrap();
                    assert!(fits(got));
                    assert_eq!(got.count_ones(), expected);
                }
            }
        }
    }
    assert_eq!(dictionary_mask(&[u64::MAX], 0).unwrap(), u64::MAX);
    assert_eq!(dictionary_mask(&[u64::MAX], 64).unwrap(), 0);
}
