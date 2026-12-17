//! T025: dual signatures on a Boolean cube. Passing this necessary filter
//! is not a certificate of a conflict or a final classification.
use super::{Deserialize, Result, Value, ensure, json, orbits::table};
use std::collections::{BTreeSet, HashMap};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    bits: usize,
    labels: Vec<usize>,
    common: Vec<usize>,
    alternatives: Vec<Vec<usize>>,
    tables: Vec<u64>,
}

// Reduce the columns modulo common ones. Each independent residual pivot
// supplies a freely chosen dual bit. Its row records all affected outputs.
fn forms(g: u64, common: &[u64], columns: &[u64]) -> Result<Vec<u64>> {
    let mut pivots = [(0u64, None); 64];
    let mut basis = Vec::new();
    for (j, &c) in common.iter().chain(columns).enumerate() {
        let mut v = g & c;
        let bit = j.checked_sub(common.len()).map_or(0, |i| 1u64 << i);
        while v != 0 {
            let pivot = &mut pivots[v.trailing_zeros() as usize];
            if pivot.0 == 0 {
                pivot.0 = v;
                if bit != 0 {
                    pivot.1 = Some(basis.len());
                    basis.push(bit);
                }
                break;
            }
            if let Some(i) = pivot.1 {
                basis[i] |= bit;
            }
            v ^= pivot.0;
        }
    }
    ensure!(basis.len() <= 17, "dual dimension exceeds 17");
    Ok(basis)
}

// Only inclusion-minimal hits survive. They are an antichain, so a
// matching is sufficient and avoids enumerating all representatives.
fn augment(
    i: usize,
    candidates: u64,
    owners: &[u64],
    seen: &mut u64,
    matched: &mut [Option<usize>; 64],
) -> bool {
    let mut opts = candidates & owners[i];
    while opts & !*seen != 0 {
        let j = (opts & !*seen).trailing_zeros() as usize;
        opts &= !(1 << j);
        *seen |= 1 << j;
        if matched[j].is_none_or(|k| augment(k, candidates, owners, seen, matched)) {
            matched[j] = Some(i);
            return true;
        }
    }
    false
}
fn passes(v: u64, owners: &[u64], below: &[u64]) -> bool {
    let n = owners.len();
    let mut missing = !v & ((1 << n) - 1);
    if missing == 0 {
        return true;
    }
    let hits = v >> n;
    let mut candidates = hits;
    for (i, &smaller) in below.iter().enumerate() {
        if hits & smaller != 0 {
            candidates &= !(1 << i);
        }
    }
    if missing.count_ones() > candidates.count_ones() {
        return false;
    }
    let mut matched = [None; 64];
    while missing != 0 {
        let i = missing.trailing_zeros() as usize;
        missing &= missing - 1;
        if !augment(i, candidates, owners, &mut 0, &mut matched) {
            return false;
        }
    }
    true
}

impl Input {
    pub fn evaluate(self) -> Result<Value> {
        let n = self.labels.len();
        ensure!(
            (1..=6).contains(&self.bits)
                && (1..=16).contains(&n)
                && self.alternatives.len() == n
                && (1..=2048).contains(&self.tables.len()),
            "invalid signature dimensions"
        );
        let size = 1 << self.bits;
        let pool: BTreeSet<_> = self.alternatives.iter().flatten().copied().collect();
        let pool: Vec<_> = pool.into_iter().collect();
        let masks: Vec<_> = self
            .labels
            .iter()
            .chain(&pool)
            .chain(&self.common)
            .copied()
            .collect();
        ensure!(
            masks.iter().all(|&x| x < size)
                && masks.iter().collect::<BTreeSet<_>>().len() == masks.len(),
            "masks must be disjoint and in range"
        );
        ensure!(
            size == 64 || self.tables.iter().all(|g| g >> size == 0),
            "table outside cube"
        );
        let owners: Vec<_> = self
            .alternatives
            .iter()
            .map(|a| {
                pool.iter()
                    .enumerate()
                    .fold(0u64, |m, (i, t)| m | (u64::from(a.contains(t)) << i))
            })
            .collect();
        let below: Vec<_> = pool
            .iter()
            .map(|t| {
                pool.iter().enumerate().fold(0u64, |m, (i, x)| {
                    m | (u64::from(x != t && x & t == *x) << i)
                })
            })
            .collect();
        let tables: Vec<_> = masks.iter().map(|&t| table(size, t)).collect();
        let (columns, common) = tables.split_at(n + pool.len());
        let mut cache = HashMap::new();
        let mut passing = Vec::new();
        let mut peak = 0;
        let mut work = 0usize;
        for (index, g) in self.tables.into_iter().enumerate() {
            let basis = forms(g, common, columns)?;
            let count = 1usize << basis.len();
            peak = peak.max(count);
            work += count;
            ensure!(work <= 16_777_216, "signature work limit");
            let mut v = 0u64;
            // Consecutive Gray code words differ at the low bit of j.
            for j in 1..count {
                v ^= basis[j.trailing_zeros() as usize];
                if v.count_ones() < n as u32 {
                    continue;
                }
                ensure!(cache.len() < 262_144, "signature cache limit");
                if *cache.entry(v).or_insert_with(|| passes(v, &owners, &below)) {
                    passing.push(index);
                    break;
                }
            }
        }
        Ok(
            json!({"kind":"signatures","peak":peak,"passing_indices":passing,"scope":"necessary_only"}),
        )
    }
}
