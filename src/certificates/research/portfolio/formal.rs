//! T001: direct coefficient-space solver. No evaluation on a reduced grid.
//! Input-only monomials are removed after multiplication, never before it.
use super::{Deserialize, Result, Value, ensure, json};
use std::collections::{BTreeMap, BTreeSet};

type Powers = Vec<u16>;
type Terms = Vec<(u16, Powers)>;
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    prime: u16,
    inputs: usize,
    rows: Vec<Terms>,
    goal: Terms,
    field_equations: bool,
    weights: Vec<Vec<u16>>,
    budgets: Vec<u16>,
}

// Sources sort below every actual monomial. Reducing the goal leaves
// negative multiplier coefficients in these entries, or a genuine pivot.
#[derive(Clone, Eq, PartialEq, Ord, PartialOrd)]
enum Key {
    Source(usize, Powers),
    Monomial(Powers),
}
type Row = BTreeMap<Key, u16>;
fn add<K: Ord>(v: &mut BTreeMap<K, u16>, k: K, c: u16, p: u16) {
    let x = (v.get(&k).copied().unwrap_or(0) + c) % p;
    if x == 0 {
        v.remove(&k);
    } else {
        v.insert(k, x);
    }
}
fn dot(a: &[u16], b: &[u16]) -> u32 {
    a.iter()
        .zip(b)
        .map(|(&x, &y)| u32::from(x) * u32::from(y))
        .sum()
}
fn product(a: &[u16], b: &[u16]) -> Powers {
    a.iter().zip(b).map(|(x, y)| x + y).collect()
}

#[derive(Default)]
struct Span {
    pivots: BTreeMap<Powers, Row>,
    work: usize,
    entries: usize,
}
impl Span {
    fn reduce(&mut self, row: &mut Row, p: u16) -> Result<()> {
        while let Some((Key::Monomial(m), &c)) = row.last_key_value() {
            let Some(pivot) = self.pivots.get(m) else {
                break;
            };
            self.work += pivot.len();
            ensure!(self.work <= 2_000_000, "formal work limit");
            for (k, y) in pivot {
                add(row, k.clone(), (p - c) * y, p);
            }
        }
        Ok(())
    }
    fn insert(&mut self, mut row: Row, p: u16) -> Result<()> {
        self.reduce(&mut row, p)?;
        let Some((Key::Monomial(m), &c)) = row.last_key_value() else {
            return Ok(());
        };
        let m = m.clone();
        self.entries += row.len();
        ensure!(self.entries <= 100_000, "formal basis limit");
        let inv = (1..p).find(|x| x * c % p == 1).unwrap();
        for value in row.values_mut() {
            *value = *value * inv % p;
        }
        self.pivots.insert(m, row);
        Ok(())
    }
}

impl Input {
    fn prepare(&mut self) -> Result<usize> {
        let p = self.prime;
        ensure!(
            matches!(p, 2 | 3 | 5 | 7 | 11 | 13) && self.rows.len() <= 32,
            "invalid prime or row count"
        );
        ensure!(
            (1..=16).contains(&self.weights.len())
                && self.weights.len() == self.budgets.len()
                && self.budgets.iter().all(|&d| d <= 16),
            "invalid budgets"
        );
        let n = self.weights[0].len();
        ensure!(
            (1..=8).contains(&n)
                && self.inputs <= n
                && self.weights.iter().all(|w| w.len() == n && !w.contains(&0)),
            "invalid weights"
        );
        ensure!(self.rows.iter().all(|g| !g.is_empty()), "zero row");
        for row in self.rows.iter().chain([&self.goal]) {
            let mut seen = BTreeSet::new();
            ensure!(
                row.len() <= 128
                    && row.iter().all(|(c, m)| (1..p).contains(c)
                        && m.len() == n
                        && m.iter().all(|&e| e <= 256)
                        && seen.insert(m)),
                "invalid polynomial"
            );
        }
        if self.field_equations {
            for i in 0..n {
                let mut x = vec![0; n];
                x[i] = 1;
                let mut power = x.clone();
                power[i] = p;
                self.rows.push(vec![(1, power), (p - 1, x)]);
            }
        }
        Ok(n)
    }
    fn projected(&self, m: &[u16]) -> bool {
        m[self.inputs..].iter().any(|&e| e != 0)
    }

    pub fn solve(mut self) -> Result<Value> {
        let n = self.prepare()?;
        let mut span = Span::default();
        let p = self.prime;
        for (i, g) in self.rows.iter().enumerate() {
            let prices: Vec<_> = self
                .weights
                .iter()
                .map(|w| g.iter().map(|(_, m)| dot(w, m)).max().unwrap())
                .collect();
            let mut stack = vec![(0, vec![0; n])];
            while let Some((first, m)) = stack.pop() {
                span.work += g.len() + n * self.weights.len();
                ensure!(span.work <= 2_000_000, "formal work limit");
                if self
                    .weights
                    .iter()
                    .zip(&prices)
                    .zip(&self.budgets)
                    .any(|((w, d), &b)| d + dot(w, &m) > u32::from(b))
                {
                    continue;
                }
                let mut column = Row::new();
                for (c, t) in g {
                    let key = product(t, &m);
                    if self.projected(&key) {
                        column.insert(Key::Monomial(key), *c);
                    }
                }
                if !column.is_empty() {
                    column.insert(Key::Source(i, m.clone()), 1);
                    span.insert(column, p)?;
                }
                for j in first..n {
                    let mut next = m.clone();
                    next[j] += 1;
                    stack.push((j, next));
                }
            }
        }
        let mut target: Row = self
            .goal
            .iter()
            .filter(|(_, m)| self.projected(m))
            .map(|(c, m)| (Key::Monomial(m.clone()), *c))
            .collect();
        span.reduce(&mut target, p)?;
        if matches!(target.last_key_value(), Some((Key::Monomial(_), _))) {
            return Ok(json!({"compatible":false,"rank":span.pivots.len()}));
        }
        let mut factors = vec![Terms::new(); self.rows.len()];
        for (key, c) in target {
            if let Key::Source(i, m) = key {
                factors[i].push((p - c, m));
            }
        }
        self.replay(factors, span.pivots.len())
    }

    // Independently expand the unprojected identity, charging each product
    // before summation. The remainder itself is the free input polynomial.
    fn replay(&self, factors: Vec<Terms>, rank: usize) -> Result<Value> {
        let mut costs = vec![0; self.weights.len()];
        let mut rem: BTreeMap<_, _> = self.goal.iter().map(|(c, m)| (m.clone(), *c)).collect();
        let mut remaining = 65_536;
        for (g, a) in self.rows.iter().zip(&factors) {
            ensure!(a.len() * g.len() <= remaining, "formal replay limit");
            remaining -= a.len() * g.len();
            for (c, m) in g {
                for (d, t) in a {
                    let e = product(m, t);
                    for (cost, w) in costs.iter_mut().zip(&self.weights) {
                        *cost = (*cost).max(dot(w, &e));
                    }
                    add(&mut rem, e, (self.prime - d) * c, self.prime);
                }
            }
        }
        ensure!(
            rem.keys().all(|m| !self.projected(m))
                && costs
                    .iter()
                    .zip(&self.budgets)
                    .all(|(&d, &b)| d <= u32::from(b)),
            "formal replay failed"
        );
        let h: Terms = rem.into_iter().map(|(m, c)| (c, m)).collect();
        Ok(json!({"compatible":true,"rank":rank,"multipliers":factors,"h":h,"costs":costs}))
    }
}
