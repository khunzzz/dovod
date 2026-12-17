//! P17 §§1–6. Compare one concrete leaf with a prediction,
//! without assuming the equality being tested or importing a size theorem.
use super::{
    algebra::{Basis, rows},
    projection::{extend, paid},
};
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};
use std::collections::BTreeMap;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    variables: usize,
    d: u32,
    budget: u32,
    core: Vec<[usize; 2]>,
}

type Pair = [usize; 2];
struct Graph(Vec<usize>);
impl Graph {
    fn new(n: usize) -> Self {
        Self((0..1 << n).collect())
    }
    fn root(&mut self, mut i: usize) -> usize {
        while self.0[i] != i {
            self.0[i] = self.0[self.0[i]];
            i = self.0[i];
        }
        i
    }
    // A paid binomial shift is an undirected edge. Component sums characterize
    // the span exactly, even after restricting to external monomials.
    fn add(&mut self, rows: &[Pair], budget: u32) {
        for &[a, b] in rows {
            let cost = a.count_ones().max(b.count_ones());
            for m in 0..self.0.len() {
                if cost + m.count_ones() <= budget {
                    let i = self.root(a | m);
                    let j = self.root(b | m);
                    self.0[i] = j;
                }
            }
        }
    }
    fn external(&mut self, n: usize) -> Basis {
        let mut roots = BTreeMap::new();
        let mut span = Basis::new();
        for m in 0..1 << n {
            if let Some(prev) = roots.insert(self.root(m), m) {
                span.insert((1u128 << m) | (1u128 << prev));
            }
        }
        span
    }
}

fn path(start: usize, len: usize) -> Vec<Pair> {
    let mut p = vec![[0, 1 << start]];
    for i in start + 1..start + len {
        let u = 1 << (i - 1);
        p.push([u, u | (1 << i)]);
    }
    p
}

fn visit(len: usize) -> Option<u32> {
    let mut g = Graph::new(len);
    let p = path(0, len);
    (1..=len as u32).find(|&cost| {
        g.add(&p, cost);
        let root = g.root(0);
        (1 << (len - 1)..1 << len).any(|m| g.root(m) == root)
    })
}

fn truth(leaf: &[Pair], n: usize, total: usize) -> ([usize; 4], bool, bool) {
    let mut counts = [0; 4];
    let mut good = true;
    let mut essential = 0usize;
    for x in 0..1 << (total - n + 2) {
        let point = (x & 3) | ((x >> 2) << n);
        let wrong = (point & (1 << (total - 1)) != 0) != (point & 3 == 3);
        let mut violations = 0usize;
        for (i, &[a, b]) in leaf.iter().enumerate() {
            if (point & a == a) != (point & b == b) {
                violations |= 1 << i;
            }
        }
        if violations == 0 {
            counts[x & 3] += 1;
            good &= !wrong;
        }
        if wrong && x & 3 == 3 && violations.is_power_of_two() {
            essential |= violations;
        }
    }
    (counts, good, essential == (1 << leaf.len()) - 1)
}

impl Input {
    pub fn evaluate(self) -> Result<Value> {
        let (n, d) = (self.variables, self.d);
        ensure!(
            (2..=4).contains(&n)
                && (3..=5).contains(&d)
                && self.budget <= 8
                && self.core.len() <= 8,
            "visits: n=2..4, d=3..5, budget<=8, at most 8 binomials"
        );
        let core = rows(&self.core.iter().map(|r| r.to_vec()).collect::<Vec<_>>(), n)?;
        let len = 1usize << (d - 3);
        let total = n + 2 * len + 5;
        let mut leaf = path(n, len);
        leaf.extend(path(n + len, len));
        let p = 1 << (n + len - 1);
        let q = p << len;
        let [u, v, l, r, y] = [0, 1, 2, 3, 4].map(|i| 1usize << (n + 2 * len + i));
        leaf.extend([
            [p | u, p | 1],
            [p | v, p | 2],
            [q | l, q | u],
            [q | r, q | v],
            [y, l | r],
        ]);
        let (counts, good, essential) = truth(&leaf, n, total);
        let mut local = Graph::new(total);
        let price = (2..=d + 1).find(|&b| {
            local.add(&leaf, b);
            local.root(y) == local.root(3)
        });
        let mut graph = Graph::new(total);
        graph.add(&leaf, self.budget);
        graph.add(&self.core, self.budget);
        let actual = graph.external(n);
        let k = paid(&core, n, self.budget);
        let previous = paid(&core, n, self.budget.saturating_sub(1));
        let prediction = extend(&k, &previous, n, d, self.budget, true);
        let matches =
            actual.rank() == prediction.rank() && actual.vectors().all(|v| prediction.contains(v));
        Ok(json!({
            "mode": "visits",
            "status": "finite_control",
            "d": d,
            "budget": self.budget,
            "variables": n,
            "leaf": leaf,
            "private": total-n,
            "extensions": counts,
            "correct_output": good,
            "essential": essential,
            "local_price": price,
            "visit_price": visit(len),
            "actual_dimension": actual.rank(),
            "predicted_dimension": prediction.rank(),
            "matches": matches
        }))
    }
}
