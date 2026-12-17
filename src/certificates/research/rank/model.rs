use super::linear::{Layer, bits, dot};
use std::collections::BTreeSet;

pub(super) type Price = [i16; 9];
pub(super) const ZERO: Price = [0; 9];
pub(super) type Rows = Vec<(Price, u32)>;
pub(super) fn le(a: Price, b: Price) -> bool {
    a.iter().zip(b).all(|(&x, y)| x <= y)
}
pub(super) fn sub(a: Price, b: Price) -> Price {
    std::array::from_fn(|k| a[k] - b[k])
}
fn join(a: Price, b: Price) -> Price {
    std::array::from_fn(|k| a[k].max(b[k]))
}
fn price(d: i16, first: i16, second: i16, rest: impl Fn(u32) -> i16) -> Price {
    std::array::from_fn(|k| {
        d * match k {
            0 => first,
            1 => second,
            _ => rest(k as u32 - 1),
        }
    })
}
pub(super) fn layer(rows: &Rows, a: Price) -> Layer {
    Layer::span(rows.iter().filter(|(p, _)| le(*p, a)).map(|&(_, v)| v))
}
pub(super) fn grid(rows: &Rows) -> BTreeSet<Price> {
    let mut nodes = BTreeSet::from([ZERO]);
    for &(w, _) in rows {
        let next: Vec<_> = nodes.iter().map(|&a| join(a, w)).collect();
        nodes.extend(next);
    }
    nodes
}
pub(super) fn q(i: u32) -> u32 {
    let [a, b, c] = [i & 1, (i >> 1) & 1, (i >> 2) & 1];
    (b * c) | ((a * c) << 1) | ((a * b) << 2)
}

pub(super) struct Family {
    pub d: i16,
    pub budget: Price,
    pub p: Rows,
    pub s: Rows,
    pub split: Rows,
    pub h: Vec<usize>,
    pub b: [Price; 7],
    pub keep: u32,
}
impl Family {
    pub(super) fn build(n: u32) -> Result<Self, String> {
        if !(1..=2).contains(&n) {
            return Err("rank: n must be in 1..=2".into());
        }
        let d = n as i16 + 1;
        let budget = [12 * d; 9];
        let x = price(d, 7, 1, |_| 1);
        let b =
            std::array::from_fn(|j| price(d, 11, 7, |k| if k == j as u32 + 1 { 9 } else { 11 }));
        let mut weights = vec![ZERO, x, x];
        let mut pairs = Vec::new();
        for i in 1..=7 {
            pairs.push((1u32 << weights.len(), i));
            weights.push(price(d, 8, 2, |k| if dot(i, k) == 0 { 8 } else { 10 }));
        }
        let mut keep = 7;
        let mut h = Vec::new();
        for c in 1..=n as i16 {
            let offset = weights.len();
            h.push(offset);
            keep |= 15 << offset;
            let mut w = price(d, 11, 7, |_| 7);
            if n > 1 {
                w[2] += c;
                w[3] += d - c;
            }
            weights.extend([w; 4]);
            for (k, &a) in b.iter().enumerate() {
                let i = k as u32 + 1;
                pairs.push((1 << weights.len(), ((8 | i) << offset) ^ q(i)));
                weights.push(a);
            }
        }
        let p: Rows = weights
            .iter()
            .enumerate()
            .map(|(j, &w)| (w, 1 << j))
            .collect();
        let mut s = Vec::new();
        let mut split = Vec::new();
        for (r, v) in pairs {
            let cost = weights[r.trailing_zeros() as usize];
            s.extend([(cost, r), (cost, r ^ v)]);
            split.extend([(cost, r), (cost, v)]);
        }
        Ok(Self {
            d,
            budget,
            p,
            s,
            split,
            h,
            b,
            keep,
        })
    }
    pub(super) fn validate(&self) -> Result<(), String> {
        let n = self.h.len();
        if !(1..=2).contains(&n)
            || self.p.len() != 10 + 11 * n
            || self.p[0] != (ZERO, 1)
            || self.s.len() != 14 + 14 * n
            || self.split.len() != self.s.len()
            || self.s[0].1 ^ self.s[1].1 != 1
        {
            return Err("bad family shape or missing unit witness".into());
        }
        for (k, &(w, v)) in self.p.iter().enumerate().skip(1) {
            if v != 1 << k
                || 2 * w[0] <= self.budget[0]
                || w.iter().zip(self.budget).any(|(&x, b)| x <= 0 || x >= b)
            {
                return Err("private weight outside affine regime".into());
            }
        }
        for (c, &h) in self.h.iter().enumerate() {
            if h != 10 + 11 * c
                || self.p[h..h + 4]
                    .iter()
                    .any(|(price, _)| *price != self.p[h].0)
                || !layer(&self.p, self.p[h].0)
                    .equal(&Layer::span(bits(7 | (15 << h)).map(|j| 1 << j)))
            {
                return Err("copy price or private layer mismatch".into());
            }
        }
        for (&(w, v), &(a, _)) in self.s.iter().zip(&self.split) {
            if v == 0
                || bits(v).any(|i| i >= self.p.len())
                || w != a
                || 2 * w[0] <= self.budget[0]
                || bits(v).fold(ZERO, |p, j| join(p, self.p[j].0)) != w
            {
                return Err("selector price mismatch".into());
            }
        }
        for (k, pair) in self.s.chunks_exact(2).enumerate() {
            let (a, r) = pair[0];
            let v = r ^ pair[1].1;
            if pair[1].0 != a
                || self.split[2 * k..2 * k + 2] != [(a, r), (a, v)]
                || self.pi(r) != 0
                || (k < 7 && v != k as u32 + 1)
            {
                return Err("unbound selector pair".into());
            }
        }
        Ok(())
    }
    // Seven g pairs, then seven f pairs per copy; use the difference row.
    pub(super) fn signal(&self, copy: usize, k: usize) -> (Price, u32) {
        self.split[2 * (7 + 7 * copy + k) + 1]
    }
    pub(super) fn pi(&self, v: u32) -> u32 {
        self.h
            .iter()
            .fold(v & 7, |out, &h| out ^ (((v >> h) & 6) << 2))
    }
}
