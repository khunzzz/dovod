//! Formal integer polynomial equality implies the same equality in the field.
//! Variables and dimensions are fixed by two small lemmas. No evaluation grid.
use super::Node;
use std::collections::BTreeMap;
use std::ops::{Add, Mul, Sub};
#[derive(Clone, Debug, PartialEq, Eq)]
struct Poly(BTreeMap<[u8; 6], i64>);
fn scalar(n: i64) -> Poly {
    Poly(BTreeMap::from([([0; 6], n)]))
}
fn var(i: usize) -> Poly {
    let mut e = [0; 6];
    e[i] = 1;
    Poly(BTreeMap::from([(e, 1)]))
}
impl Add for Poly {
    type Output = Self;
    fn add(mut self, other: Self) -> Self {
        for (e, v) in other.0 {
            *self.0.entry(e).or_default() += v;
        }
        self.0.retain(|_, k| *k != 0);
        self
    }
}
impl Mul for Poly {
    type Output = Self;
    fn mul(self, other: Self) -> Self {
        let mut p = Self(BTreeMap::new());
        for (a, v) in self.0 {
            for (b, w) in &other.0 {
                let e = std::array::from_fn(|i| a[i] + b[i]);
                *p.0.entry(e).or_default() += v * w;
            }
        }
        p.0.retain(|_, k| *k != 0);
        p
    }
}
impl Sub for Poly {
    type Output = Self;
    fn sub(self, rhs: Self) -> Self {
        self + scalar(-1) * rhs
    }
}
pub(super) fn identity(n: &Node) -> bool {
    let [p, q, r, s] = n.weights.map(|v| scalar(i64::from(v)));
    let c = scalar(i64::from(n.add));
    if n.child.is_none() {
        let [x, t, y, z] = std::array::from_fn(var);
        let e = y.clone() - x.clone() * x.clone() - c.clone();
        let f = z.clone() - t.clone() * t.clone() - c;
        // z-y = (p*t+q*x)*(t-x) + r*f+s*e
        z - y == (p * t.clone() + q * x.clone()) * (t - x) + r * f + s * e
    } else {
        let [dx, du, dv, dy, a, b] = std::array::from_fn(var);
        let left = du.clone() - a.clone() * dx.clone();
        let right = dv.clone() - b.clone() * du;
        let shift = dy.clone() - dv;
        // a and b are distinct formal factors from two child instances.
        dy == p * b.clone() * a * dx + q * b * left + r * right + s * shift
    }
}
