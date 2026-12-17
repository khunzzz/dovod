//! T020/T024: Burnside count using fixed functions, not a list of representatives.
use super::{Deserialize, Result, Value, ensure, json};
use std::collections::BTreeSet;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    bits: usize,
    labels: Vec<usize>,
    fixed: Vec<usize>,
    supports: Vec<usize>,
    #[serde(default)]
    translations_only: bool,
}

fn permutations(axes: &mut [usize], i: usize, visit: &mut impl FnMut(&[usize])) {
    if i == axes.len() {
        visit(axes);
        return;
    }
    for j in i..axes.len() {
        axes.swap(i, j);
        permutations(axes, i + 1, visit);
        axes.swap(i, j);
    }
}

fn rename(mask: usize, axes: &[usize]) -> usize {
    axes.iter()
        .enumerate()
        .fold(0, |m, (i, j)| m | (((mask >> i) & 1) << j))
}

pub(super) fn table(size: usize, monomial: usize) -> u64 {
    (0..size)
        .filter(|x| x & monomial == monomial)
        .fold(0, |v, i| v | (1 << i))
}

// A fixed polynomial has zero difference from its transform on every point.
// The constant is free. All other coefficients are variables in this system.
fn fixed_dimension(columns: impl Iterator<Item = u64>) -> usize {
    let mut pivots = [0u64; 64];
    let mut free = 1;
    for mut v in columns {
        while v != 0 {
            let i = v.trailing_zeros() as usize;
            if pivots[i] == 0 {
                pivots[i] = v;
                break;
            }
            v ^= pivots[i];
        }
        free += usize::from(v == 0);
    }
    free
}

impl Input {
    pub fn evaluate(self) -> Result<Value> {
        ensure!((1..=6).contains(&self.bits), "expected 1..6 bits");
        let size = 1 << self.bits;
        let sets = [&self.labels, &self.fixed, &self.supports];
        for s in sets {
            ensure!(
                s.len() <= size
                    && s.iter().all(|&x| x < size)
                    && s.iter().collect::<BTreeSet<_>>().len() == s.len(),
                "invalid mask list"
            );
        }
        ensure!(!self.supports.contains(&0), "constant is implicit");
        for &s in &self.supports {
            ensure!(
                (1..s).all(|t| t & s != t || self.supports.contains(&t)),
                "support not downward closed"
            );
        }
        let tables: Vec<_> = (0..size).map(|s| table(size, s)).collect();
        let mut hist = vec![0u64; self.supports.len() + 2];
        let mut axes: Vec<_> = (0..self.bits).collect();
        let start = if self.translations_only { self.bits } else { 0 };
        permutations(&mut axes, start, &mut |perm| {
            let image: Vec<_> = (0..size).map(|m| rename(m, perm)).collect();
            if !sets
                .iter()
                .all(|set| set.iter().all(|&s| set.contains(&image[s])))
            {
                return;
            }
            for shift in 0..size {
                let dim = fixed_dimension(self.supports.iter().map(|&s| {
                    let moved = (0..size).fold(0, |acc, x| {
                        acc | (((tables[image[s]] >> (x ^ shift)) & 1) << x)
                    });
                    tables[s] ^ moved
                }));
                hist[dim] += 1;
            }
        });
        let actions = hist.iter().sum::<u64>();
        let sum = hist
            .iter()
            .enumerate()
            .map(|(i, &n)| u128::from(n) << i)
            .sum::<u128>();
        ensure!(
            sum.is_multiple_of(u128::from(actions)),
            "invalid group average"
        );
        let orbits = sum / u128::from(actions);
        // Including the constant allows 2^64 functions, but nontrivial
        // translations identify at least two when the whole cube is used.
        Ok(
            json!({"kind":"orbits","orbits":u64::try_from(orbits)?,"permutations":actions/size as u64,"fixed_dimension_histogram":hist}),
        )
    }
}
