//! Consequences of several equations on one trial coordinate. Operate on
//! monic polynomials X^d - sum_i a[i] X^i. The coefficients can depend on
//! previous roots and inputs, so arbitrary nonzero *expressions* need not
//! be invertible. Every division below is monic or by a field constant.
use super::*;

impl State {
    // The returned quotient and remainder use ordinary ascending
    // coefficients, including the leading one of the quotient.
    fn divide(&mut self, a: &[Edge], b: &[Edge]) -> Result<(Vec<Edge>, Vec<Edge>)> {
        ensure!(
            !b.is_empty() && a.len() >= b.len(),
            "invalid monic division"
        );
        let mut r: Vec<_> = a.iter().map(|x| x.scale(-F::one())).collect();
        r.push(Edge::unit(0));
        let mut q = vec![Edge::zero(); r.len() - b.len()];
        for i in (0..q.len()).rev() {
            self.graph.charge(1)?;
            let carry = r.pop().unwrap();
            q[i] = carry;
            if carry.k.is_zero() {
                continue;
            }
            for (j, &x) in b.iter().enumerate() {
                if x.k.is_zero() {
                    continue;
                }
                let term = self.graph.times(carry, x, &self.widths, 0)?;
                r[i + j] = self.graph.plus(r[i + j], term, 0)?;
            }
        }
        while r.last().is_some_and(|x| x.k.is_zero()) {
            r.pop();
        }
        Ok((q, r))
    }

    // Every normalized remainder vanishes wherever both equations hold.
    // Even an interrupted chain gives that implication. Only an exact
    // termination establishes divisibility by the last polynomial.
    fn common(&mut self, mut a: Vec<Edge>, mut b: Vec<Edge>) -> Result<(Vec<Edge>, bool)> {
        if a.len() < b.len() {
            std::mem::swap(&mut a, &mut b);
        }
        loop {
            let (_, mut r) = self.divide(&a, &b)?;
            let Some(lead) = r.pop() else {
                return Ok((b, true));
            };
            if r.is_empty() || lead.id != 0 {
                return Ok((b, false));
            }
            let scale = -lead.k.inverse();
            for x in &mut r {
                *x = x.scale(scale);
            }
            a = b;
            b = r;
        }
    }

    // A multiple root of f has multiplicity exactly one less in f'
    // (d <= 64 < characteristic). Thus division by a common divisor of
    // f and f' never removes the last copy of any root. f' itself is
    // never treated as an equation of the circuit.
    fn remove_multiplicity(&mut self, f: &[Edge]) -> Result<Option<Vec<Edge>>> {
        if f.len() < 2 {
            return Ok(None);
        }
        let inverse = F::from(f.len() as u32).inverse();
        let derivative = f
            .iter()
            .enumerate()
            .skip(1)
            .map(|(i, a)| a.scale(F::from(i as u32) * inverse))
            .collect();
        let (divisor, exact) = self.common(f.to_vec(), derivative)?;
        if !exact {
            return Ok(None);
        }
        let (mut q, r) = self.divide(f, &divisor)?;
        ensure!(
            r.is_empty() && q.pop() == Some(Edge::unit(0)) && !q.is_empty(),
            "inexact square-free quotient"
        );
        for x in &mut q {
            *x = x.scale(-F::one());
        }
        Ok(Some(q))
    }

    // Compute residuals in the original extension, before changing its
    // defining polynomial. A residual may only shrink the degree.
    pub(super) fn reduce(
        &mut self,
        c: &Circuit<F>,
        root: Witness,
        candidates: impl IntoIterator<Item = usize>,
    ) -> Result<Option<(Vec<Edge>, Vec<usize>)>> {
        let v = self
            .graph
            .top(self.values[&root][0].id)
            .ok_or_else(|| eyre!("missing root"))?;
        let mut f = if let Some(&(a, b)) = self.graph.squares.get(&v) {
            vec![a, b]
        } else {
            self.graph
                .powers
                .get(&v)
                .ok_or_else(|| eyre!("missing monic relation"))?
                .clone()
        };
        let degree = f.len();
        let mut used = vec![];
        for id in candidates {
            if f.len() == 1 {
                break;
            }
            let Some(other) = self.relation(row(c, id)?, v)? else {
                continue;
            };
            let (g, _) = self.common(f.clone(), other)?;
            if g.len() < f.len() {
                used.push(id);
                f = g;
            }
        }
        if let Some(g) = self.remove_multiplicity(&f)? {
            f = g;
        }
        Ok((f.len() < degree).then_some((f, used)))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    // Build the product directly, without using division, DAG arithmetic
    // or the formal derivative in the implementation.
    fn factors(counts: &[usize]) -> Vec<Edge> {
        let mut p = vec![F::one()];
        for (i, &n) in counts.iter().enumerate() {
            let root = F::from(i as u32) - F::one();
            for _ in 0..n {
                let mut next = vec![F::zero(); p.len() + 1];
                for (j, &k) in p.iter().enumerate() {
                    next[j] -= k * root;
                    next[j + 1] += k;
                }
                p = next;
            }
        }
        assert_eq!(p.pop(), Some(F::one()));
        p.into_iter().map(|x| Edge::constant(-x)).collect()
    }

    fn state() -> State {
        State {
            graph: Diagram {
                fuel: BUDGET,
                ..Default::default()
            },
            values: BTreeMap::new(),
            widths: vec![],
            shared: 0,
        }
    }

    #[test]
    fn monic_multiplicity_retains_exactly_the_distinct_factors() {
        for mask in 1..256 {
            let counts: Vec<usize> = (0..4).map(|i| (mask >> (2 * i)) & 3).collect();
            let original = factors(&counts);
            let reduced = state()
                .remove_multiplicity(&original)
                .unwrap()
                .unwrap_or(original);
            let distinct: Vec<_> = counts.iter().map(|&n| usize::from(n != 0)).collect();
            assert!(reduced == factors(&distinct), "{counts:?}");
        }
    }

    #[test]
    fn monic_common_matches_every_nonempty_intersection() {
        let counts = |n: usize| [n % 3, (n / 3) % 3, n / 9];
        for i in 1..27 {
            for j in 1..27 {
                let (a, b) = (counts(i), counts(j));
                let common: Vec<_> = a.iter().zip(b).map(|(&x, y)| x.min(y)).collect();
                let (r, exact) = state().common(factors(&a), factors(&b)).unwrap();
                let expected = factors(&common);
                assert_eq!(exact, !expected.is_empty());
                if exact {
                    assert!(r == expected, "{a:?}, {b:?}");
                }
            }
        }
    }
}
