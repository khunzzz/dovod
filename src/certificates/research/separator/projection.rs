use super::algebra::{Basis, bits, polynomial, rows, shift, value};
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize, serde::Serialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    pub variables: usize,
    pub d: u32,
    pub budget: u32,
    pub core: Vec<Vec<usize>>,
    pub target: Vec<usize>,
}

pub(super) fn paid(core: &[u128], n: usize, budget: u32) -> Basis {
    let mut result = Basis::new();
    for &row in core {
        let degree = bits(row).map(usize::count_ones).max().unwrap_or(0);
        for m in 0usize..1 << n {
            if degree + m.count_ones() <= budget {
                result.insert(shift(row, m));
            }
        }
    }
    result
}

// A_j = P_j + ab P_{j-1}; B_j = P_j + a P_j + b P_j.
pub(super) fn extend(
    k: &Basis,
    previous: &Basis,
    n: usize,
    d: u32,
    budget: u32,
    peak: bool,
) -> Basis {
    let mut allowed = 0u128;
    for m in 0usize..1 << n {
        let discount = if peak { m & 3 != 0 } else { m & 3 == 3 };
        if d + m.count_ones() <= budget + u32::from(discount) {
            allowed |= 1u128 << m;
        }
    }
    let mut result = k.clone();
    for row in previous.intersection(allowed) {
        result.insert(shift(row, 3));
    }
    result
}

impl Input {
    pub fn evaluate(self) -> Result<Value> {
        let n = self.variables;
        ensure!(
            (2..=7).contains(&n) && (7..=32).contains(&self.d) && self.budget <= 64,
            "expected n=2..7, d=7..32, budget<=64"
        );
        let core = rows(&self.core, n)?;
        let f = polynomial(&self.target, n)?;
        let k = paid(&core, n, self.budget);
        let prev = paid(&core, n, self.budget.saturating_sub(1));
        let long = extend(&k, &prev, n, self.d, self.budget, false);
        let peak = extend(&k, &prev, n, self.d, self.budget, true);
        let diff = peak
            .vectors()
            .find(|&p| !long.contains(p))
            .map(|p| bits(p).collect::<Vec<_>>());
        Ok(json!({
            "mode": "projection",
            "budget": self.budget,
            "d": self.d,
            "variables": n,
            "common_zero": (0..1<<n).find(|&x|core.iter().all(|&p|!value(p,x))),
            "dimensions": {"core": k.rank(),
            "long": long.rank(),
            "peak": peak.rank()},
            "target": {"core": k.contains(f),
            "long": long.contains(f),
            "peak": peak.contains(f)},
            "peak_not_long": diff
        }))
    }
}
