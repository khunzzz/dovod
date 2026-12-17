//! Finite coefficient test T016. Unit weights specialize to T012 (also T008 at 3).
use super::{
    algebra::{Basis, bits, shift, value},
    leaf::{Leaf, Weight, degree},
};
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeSet;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    leaf: Leaf,
    budget: Weight,
    palette: Vec<Weight>,
    nonempty: bool,
    free_h: bool,
}

fn le(a: &Weight, b: &Weight) -> bool {
    a.iter().zip(b).all(|(x, y)| x <= y)
}

fn sum(a: &Weight, b: &Weight) -> Weight {
    a.iter().zip(b).map(|(x, y)| x + y).collect()
}

fn subtract(a: &Weight, b: &Weight) -> Option<Weight> {
    a.iter().zip(b).map(|(x, y)| x.checked_sub(*y)).collect()
}

fn envelope<'a>(weights: impl Iterator<Item = &'a Weight>, k: usize) -> Weight {
    weights.fold(vec![0; k], |mut v, w| {
        for (x, y) in v.iter_mut().zip(w) {
            *x = (*x).max(*y);
        }
        v
    })
}

// Retain all reachable nonzero sums for coordinatewise maxima; for the
// independent parameters use only the Pareto frontier, not its envelope.
fn reachable(palette: &[Weight], budget: &Weight) -> Result<Vec<Weight>> {
    let mut sums = BTreeSet::new();
    let mut stack = vec![vec![0; budget.len()]];
    while let Some(v) = stack.pop() {
        for w in palette {
            let p = sum(&v, w);
            if le(&p, budget) && sums.insert(p.clone()) {
                ensure!(sums.len() <= 256, "more than 256 palette sums");
                stack.push(p);
            }
        }
    }
    Ok(sums.into_iter().collect())
}

fn maximal(sums: &[Weight], b: &Weight) -> Vec<Weight> {
    let mut frontier: Vec<Weight> = vec![];
    for w in sums.iter().rev().filter(|w| le(w, b)) {
        if !frontier.iter().any(|v| le(w, v)) {
            frontier.push(w.clone());
        }
    }
    frontier
}

fn accumulate(coeff: &mut [u128], row: u128, s: usize, t: usize) {
    for m in bits(row) {
        coeff[m >> s] ^= 1u128 << ((m % (1 << s)) | t);
    }
}

impl Input {
    pub fn evaluate(self) -> Result<Value> {
        let l = &self.leaf;
        let k = l.loss.len();
        let s = l.separator;
        let rows = l.validate(&self.palette)?;
        ensure!(
            self.budget.len() == k && self.budget.iter().all(|&x| x <= 64),
            "budget 0..64 per profile"
        );
        ensure!(
            l.weights[..s].iter().all(|w| self.palette.contains(w)),
            "fixed-budget palette must include all separator types"
        );
        let sums = reachable(&self.palette, &self.budget)?;
        let degrees: Vec<_> = (0..1 << l.weights.len())
            .map(|m| degree(&l.weights, m, k))
            .collect();
        let private = 1usize << (l.weights.len() - s);
        let mut fixed = vec![0u128; private];
        let mut choices = vec![];
        let mut params = l.weights[..s].to_vec();
        for h in rows {
            let cost = envelope(bits(h).map(|m| &degrees[m]), k);
            for beta in 0..private {
                let Some(b) = subtract(&self.budget, &sum(&cost, &degrees[beta << s])) else {
                    continue;
                };
                let row = shift(h, beta << s);
                if row == 0 {
                    continue;
                }
                let front = maximal(&sums, &b);
                if front.is_empty() {
                    ensure!(choices.len() < 10, "more than 10 constant coefficients");
                    choices.push(row);
                }
                for w in front {
                    ensure!(
                        params.len() < 7,
                        "more than 7 separator and parameter variables"
                    );
                    accumulate(&mut fixed, row, s, 1 << params.len());
                    params.push(w);
                }
            }
        }
        let size = 1usize << params.len();
        let cases = 1usize << choices.len();
        ensure!(
            size * private * cases <= 1_048_576,
            "coefficient test exceeds work bound"
        );
        let output = sum(&self.budget, &l.loss);
        let mut allowed = vec![vec![]; private];
        for a in 1..private {
            let Some(u) = subtract(&self.budget, &degrees[a << s]) else {
                continue;
            };
            let v = envelope(sums.iter().filter(|p| le(p, &u)), k);
            if v[0] > 0 {
                allowed[a] = (0..size)
                    .filter(|&m| le(&sum(&v, &degree(&params, m, k)), &output))
                    .collect();
            }
        }
        let mut tested = 0;
        let mut failure = None;
        for choice in 0..cases {
            let mut coeff = fixed.clone();
            for i in bits(choice as u128) {
                accumulate(&mut coeff, choices[i], s, 0);
            }
            let active: Vec<_> = (1..private).filter(|&a| coeff[a] != 0).collect();
            if active.iter().any(|&a| allowed[a].is_empty()) {
                continue;
            }
            let zero = (0..size).find(|&x| active.iter().all(|&a| !value(coeff[a], x)));
            if self.nonempty && zero.is_none() {
                continue;
            }
            tested += 1;
            let mut span = Basis::new();
            if self.free_h && !self.nonempty {
                span.insert(1);
            }
            for &a in &active {
                for &m in &allowed[a] {
                    span.insert(shift(coeff[a], m));
                }
            }
            if !span.contains(coeff[0]) {
                let rank = span.rank();
                span.insert(coeff[0]);
                failure = Some(json!({
                    "constant_mask": choice,
                    "common_zero": zero,
                    "rank": rank,
                    "augmented_rank": span.rank(),
                    "coefficients": coeff.into_iter().map(|p|bits(p).collect::<Vec<_>>()).collect::<Vec<_>>()
                }));
                break;
            }
        }
        Ok(json!({
            "mode": "block",
            "transfer": failure.is_none(),
            "tested": tested,
            "constant_cases": cases,
            "parameter_weights": &params[s..],
            "failure": failure
        }))
    }
}
