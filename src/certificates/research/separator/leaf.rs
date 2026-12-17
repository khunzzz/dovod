use super::algebra::{bits, rows, value};
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
pub(super) type Weight = Vec<u32>;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Leaf {
    pub separator: usize,
    pub weights: Vec<Weight>,
    pub loss: Weight,
    pub rows: Vec<Vec<usize>>,
}

pub(super) fn degree(weights: &[Weight], m: usize, k: usize) -> Weight {
    (0..k)
        .map(|i| bits(m as u128).map(|b| weights[b][i]).sum())
        .collect()
}

impl Leaf {
    pub fn validate(&self, palette: &[Weight]) -> Result<Vec<u128>> {
        let k = self.loss.len();
        let n = self.weights.len();
        ensure!(
            (1..=4).contains(&k) && self.loss.iter().all(|&x| x <= 64),
            "1..4 profiles, losses 0..64"
        );
        ensure!(
            self.separator < n && n <= 7,
            "expected at least one private variable and at most 7 variables"
        );
        ensure!(
            palette.len() <= 6
                && self
                    .weights
                    .iter()
                    .chain(palette)
                    .all(|w| w.len() == k && w.iter().all(|&x| (1..=64).contains(&x))),
            "at most 6 palette types; positive weights 1..64 for each profile"
        );
        let ps = rows(&self.rows, n)?;
        for s in 0..1 << self.separator {
            ensure!(
                (0..1 << (n - self.separator))
                    .any(|y| ps.iter().all(|&p| !value(p, s | (y << self.separator)))),
                "leaf has empty fiber at {s}"
            );
        }
        Ok(ps)
    }
}
