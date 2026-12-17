//! T016–T025, one reduced row with exact budgets. Bit j of a u128
//! denotes the coefficient of monomial j (itself a subset of the axes).
use super::{Deserialize, Result, Value, ensure, json};

#[derive(Deserialize)]
#[serde(rename_all = "snake_case")]
pub(super) enum Family {
    Axis,
    Layer,
}

pub(super) fn generate(bits: u8, family: Family) -> Result<Value> {
    ensure!((2..=7).contains(&bits), "expected 2..7 bits");
    let d = usize::from(bits);
    let z = 1usize << (d - 1);
    let (row, rhs, weights) = match family {
        Family::Axis => (
            (0..2 * z - 1).collect(),
            (0..2 * z).collect(),
            (0..d)
                .map(|i| {
                    let mut w = vec![1; d];
                    w[i] = 2;
                    w
                })
                .collect(),
        ),
        Family::Layer => {
            ensure!(bits >= 3, "layer needs at least three bits");
            let s = (u32::from(bits) - 1) / 2;
            let row: Vec<_> = (0..z)
                .filter(|i| i.count_ones() < u32::from(bits) - s)
                .collect();
            let rhs = (0..z).chain(row.iter().map(|&i| z + i)).collect();
            let weights = (0..z)
                .filter(|i| i.count_ones() == s)
                .map(|i| {
                    let mut w: Vec<_> = (0..d - 1).map(|j| 1 + ((i >> j) & 1) as u32).collect();
                    w.push(2 * s - 1);
                    w
                })
                .collect();
            (row, rhs, weights)
        }
    };
    check(bits, row, rhs, weights)
}

fn terms(mut x: u128) -> impl Iterator<Item = usize> {
    std::iter::from_fn(move || {
        if x == 0 {
            return None;
        }
        let i = x.trailing_zeros() as usize;
        x &= x - 1;
        Some(i)
    })
}
fn support(x: u128) -> Vec<usize> {
    terms(x).collect()
}
fn pack(size: usize, indices: &[usize]) -> Result<u128> {
    let mut x = 0;
    for &i in indices {
        ensure!(
            i < size && x & (1u128 << i) == 0,
            "invalid or duplicate mask"
        );
        x |= 1u128 << i;
    }
    Ok(x)
}
fn parity(x: u128) -> bool {
    x.count_ones() % 2 == 1
}

// Keep the combination vector alongside every pivot. A missing pivot
// separates the remainder; back substitution pulls it to the original rows.
struct Basis {
    rows: [(u128, u128); 128],
    rank: usize,
}
impl Basis {
    fn new() -> Self {
        Self {
            rows: [(0, 0); 128],
            rank: 0,
        }
    }
    fn reduce(&self, mut x: u128) -> (u128, u128) {
        let mut a = 0;
        while x != 0 {
            let (p, b) = self.rows[x.trailing_zeros() as usize];
            if p == 0 {
                break;
            }
            x ^= p;
            a ^= b;
        }
        (x, a)
    }
    fn add(&mut self, i: usize, x: u128) {
        let (r, a) = self.reduce(x);
        if r != 0 {
            self.rank += 1;
            self.rows[r.trailing_zeros() as usize] = (r, a ^ (1u128 << i));
        }
    }
    fn solve(&self, y: u128) -> Option<u128> {
        let (r, a) = self.reduce(y);
        (r == 0).then_some(a)
    }
    fn separator(&self, y: u128) -> u128 {
        let (r, _) = self.reduce(y);
        let mut dual = 1u128 << r.trailing_zeros();
        for (i, &(p, _)) in self.rows.iter().enumerate().rev() {
            if parity(p & dual) {
                dual |= 1u128 << i;
            }
        }
        dual
    }
}
fn span(cols: &[u128], allow: impl Fn(usize) -> bool) -> Basis {
    let mut b = Basis::new();
    for (i, &x) in cols.iter().enumerate() {
        if allow(i) {
            b.add(i, x);
        }
    }
    b
}

fn degree(a: u128, costs: &[u64]) -> u64 {
    terms(a).map(|j| costs[j]).max().unwrap_or(0)
}
fn contains(a: usize, b: usize) -> bool {
    a & b == b
}

pub(super) fn check(
    bits: u8,
    row: Vec<usize>,
    rhs: Vec<usize>,
    weights: Vec<Vec<u32>>,
) -> Result<Value> {
    ensure!(
        (1..=7).contains(&bits) && (1..=64).contains(&weights.len()),
        "expected 1..7 bits and 1..64 profiles"
    );
    ensure!(
        weights
            .iter()
            .all(|w| w.len() == bits as usize && !w.contains(&0)),
        "positive weights of length bits required"
    );
    let size = 1usize << bits;
    let g = pack(size, &row)?;
    let f = pack(size, &rhs)?;
    ensure!(g != 0, "empty row");
    let cols: Vec<_> = (0..size)
        .map(|s| terms(g).fold(0u128, |a, t| a ^ (1u128 << (s | t))))
        .collect();
    let mut failures = vec![0u64; size];
    let mut extra = vec![0u64; size];
    let mut budgets = Vec::new();
    for (i, w) in weights.iter().enumerate() {
        let costs: Vec<u64> = (0..size)
            .map(|s| {
                w.iter()
                    .enumerate()
                    .filter(|(j, _)| s & (1 << j) != 0)
                    .map(|(_, &x)| u64::from(x))
                    .sum()
            })
            .collect();
        let (dg, df) = (degree(g, &costs), degree(f, &costs));
        budgets.push(df);
        for (s, cost) in costs.iter().enumerate() {
            let gap = (dg + cost).saturating_sub(df);
            extra[s] = extra[s].max(gap);
            if gap > 0 {
                failures[s] |= 1u64 << i;
            }
        }
    }
    let base = span(&cols, |s| failures[s] == 0);
    let solution = base.solve(f);
    let mut ordered: Vec<_> = (0..size).collect();
    ordered.sort_by_key(|&s| extra[s]);
    // Start with the exact budget, including the empty representation of zero.
    let slack = if solution.is_some() {
        Some(0)
    } else {
        let mut all = Basis::new();
        ordered.into_iter().find_map(|s| {
            all.add(s, cols[s]);
            all.solve(f).map(|_| extra[s])
        })
    };
    let mut deletions = Vec::new();
    let mut private = Vec::new();
    let lambda = solution.is_none().then(|| base.separator(f));
    let mut pair_regime = true;
    for i in 0..weights.len() {
        let flag = 1u64 << i;
        let allowed = |s: usize| failures[s] & !flag == 0;
        let space = span(&cols, allowed);
        let a = space.solve(f);
        let mut pair = None;
        if let (Some(a), Some(l)) = (a, lambda) {
            let label = terms(a)
                .find(|&s| parity(l & cols[s]))
                .ok_or_else(|| color_eyre::eyre::eyre!("missing private term"))?;
            ensure!(failures[label] == flag, "not private");
            private.push(label);
            // T022: force one violating pair and forbid all its strict multiples.
            for s in (0..size).filter(|&s| s.count_ones() == 2 && failures[s] == flag) {
                if let Some(b) = span(&cols, |t| allowed(t) && !contains(t, s)).solve(f ^ cols[s]) {
                    pair = Some(json!({"label":s,"multiplier":support(b|(1u128<<s))}));
                    break;
                }
            }
            pair_regime &= pair.is_some();
        }
        deletions.push(
            json!({"removed":i,"rank":space.rank,"multiplier":a.map(support),"maximal_pair":pair}),
        );
    }
    let minimal = private.len() == weights.len();
    let dual = if let Some(l) = lambda {
        let active: Vec<_> = (0..size).filter(|&s| parity(l & cols[s])).collect();
        ensure!(
            parity(l & f) && active.iter().all(|&s| failures[s] != 0),
            "invalid separator"
        );
        let expanded: Vec<_> = (0..size)
            .filter(|&s| !active.iter().any(|&t| contains(s, t)))
            .collect();
        let decomposition =
            super::width::decompose(active.len(), |i, j| contains(active[j], active[i]));
        Some(json!({
            "coefficients": support(l),
            "active": active,
            "active_poset": decomposition,
            "expanded_zero_ideal": expanded,
            "private_antichain": private
        }))
    } else {
        None
    };
    Ok(json!({
        "kind": "cube",
        "bits": bits,
        "row": row,
        "rhs": rhs,
        "weights": weights,
        "budgets": budgets,
        "common_rank": base.rank,
        "unrestricted": slack.is_some(),
        "slack": slack,
        "compatible": solution.is_some(),
        "multiplier": solution.map(support),
        "minimal_conflict": minimal,
        "pair_regime": minimal&&pair_regime,
        "dual": dual,
        "deletions": deletions
    }))
}
// T021 §1: independently compute the graded rank, not just the bound.
pub(super) fn shadow(bits: u8, points: &[usize], reflection: usize) -> Result<Value> {
    ensure!(
        (1..=7).contains(&bits) && reflection < (1usize << bits),
        "expected 1..7 bits and a reflection mask"
    );
    let size = 1usize << bits;
    let set = pack(size, points)?;
    let covered = (0..size).all(|x| set & ((1u128 << x) | (1u128 << (x ^ reflection))) != 0);
    let mut space = Basis::new();
    let mut increments = Vec::new();
    let mut lower = Vec::new();
    let mut standard = Vec::new();
    for j in 0..=u32::from(bits) {
        let before = space.rank;
        for s in (0..size).filter(|s| s.count_ones() == j) {
            let col = points
                .iter()
                .filter(|&&x| contains(x, s))
                .fold(0u128, |a, &x| a | (1u128 << x));
            if space.solve(col).is_none() {
                standard.push(s);
                space.add(s, col);
            }
        }
        let delta = space.rank - before;
        increments.push(delta);
        if covered && j > 0 && 2 * j <= u32::from(bits) {
            let bound = (0..size / 2).filter(|s| s.count_ones() == j).count();
            ensure!(delta >= bound, "reflected rank below bound");
            lower.push(bound);
        }
    }
    Ok(json!({
        "kind": "shadow",
        "covered": covered,
        "increments": increments,
        "lower_from_degree_one": lower,
        "standard": standard
    }))
}
