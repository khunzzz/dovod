//! Exact polynomial decision diagrams. A weighted edge denotes k times
//! either 1 (terminal) or the polynomial of its node. A node is L + v H.
//! The high edge has weight one. Its original weight is factored out,
//! so scalar multiples of large subexpressions share one node.
use super::*;
pub(in crate::certificates) mod tower;

const LIMIT: usize = 131_072;
const DEPTH: usize = 320;

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Edge {
    id: usize,
    k: F,
}

impl Edge {
    fn constant(k: F) -> Self {
        Self { id: 0, k }
    }

    fn zero() -> Self {
        Self::constant(F::zero())
    }

    fn unit(id: usize) -> Self {
        Self { id, k: F::one() }
    }

    fn scale(self, k: F) -> Self {
        if k.is_zero() {
            Self::zero()
        } else {
            Self {
                id: self.id,
                k: self.k * k,
            }
        }
    }
}

#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
struct Node {
    var: u32,
    low: Edge,
    high: usize,
}

#[derive(Default)]
struct Diagram {
    nodes: Vec<Node>,
    unique: BTreeMap<Node, usize>,
    sums: BTreeMap<(usize, usize, F), Edge>,
    products: BTreeMap<(usize, usize), Edge>,
    values: BTreeMap<u32, Edge>,
    // Installed once, before the first use of a new quadratic root.
    // Both coefficients refer exclusively to older variables.
    squares: BTreeMap<u32, (Edge, Edge)>,
    // Higher monic pivots v^d = sum_i coeff[i] v^i, in ascending order.
    powers: BTreeMap<u32, Vec<Edge>>,
    fuel: usize,
}

impl Diagram {
    // All recursive products have already been reduced. The only possible
    // overflow in L + v H is the coefficient of v^d at the end of H.
    fn shifted(
        &mut self,
        v: u32,
        low: Edge,
        high: Edge,
        widths: &[Option<u32>],
        depth: usize,
    ) -> Result<Edge> {
        let value = self.branch(v, low, high)?;
        let Some(d) = self.powers.get(&v).map(Vec::len) else {
            return Ok(value);
        };
        let mut carry = value;
        let mut coeff = Vec::new();
        for _ in 0..d {
            self.charge(1)?;
            if self.top(carry.id) != Some(v) {
                return Ok(value);
            }
            let (low, high) = self.split(carry, v);
            coeff.push(low);
            carry = high;
        }
        ensure!(self.top(carry.id) < Some(v), "unreduced monic product");
        let mut r = Edge::zero();
        for (i, a) in coeff.into_iter().enumerate().rev() {
            let b = self.times(carry, self.powers[&v][i], widths, depth + 1)?;
            let sum = self.plus(a, b, depth + 1)?;
            r = self.branch(v, sum, r)?;
        }
        Ok(r)
    }
}

impl Diagram {
    fn charge(&mut self, n: usize) -> Result<()> {
        self.fuel = self
            .fuel
            .checked_sub(n)
            .ok_or_else(|| eyre!("symbolic work budget exceeded"))?;
        Ok(())
    }

    fn top(&self, id: usize) -> Option<u32> {
        id.checked_sub(1).map(|i| self.nodes[i].var)
    }

    fn split(&self, a: Edge, v: u32) -> (Edge, Edge) {
        if self.top(a.id) != Some(v) {
            return (a, Edge::zero());
        }
        let node = self.nodes[a.id - 1];
        (
            node.low.scale(a.k),
            Edge {
                id: node.high,
                k: a.k,
            },
        )
    }

    fn branch(&mut self, v: u32, low: Edge, high: Edge) -> Result<Edge> {
        if high.k.is_zero() {
            return Ok(low);
        }
        // Variables descend along paths. Only another power of v can
        // repeat its index, and only along the high edge.
        ensure!(
            self.top(low.id) < Some(v) && self.top(high.id) <= Some(v),
            "unordered diagram"
        );
        let low = if high.k == F::one() || low.k.is_zero() {
            low
        } else {
            low.scale(high.k.inverse())
        };
        let node = Node {
            var: v,
            low,
            high: high.id,
        };
        let id = if let Some(&id) = self.unique.get(&node) {
            id
        } else {
            ensure!(self.nodes.len() < LIMIT, "diagram node limit");
            self.nodes.push(node);
            let id = self.nodes.len();
            self.unique.insert(node, id);
            id
        };
        Ok(Edge { id, k: high.k })
    }

    fn plus(&mut self, mut a: Edge, mut b: Edge, depth: usize) -> Result<Edge> {
        self.charge(1)?;
        if a.k.is_zero() {
            return Ok(b);
        }
        if b.k.is_zero() {
            return Ok(a);
        }
        if a.id == b.id {
            return Ok(Edge::unit(a.id).scale(a.k + b.k));
        }
        ensure!(depth < DEPTH, "diagram recursion limit");
        if a.id < b.id {
            std::mem::swap(&mut a, &mut b);
        }
        let ratio = if a.k == F::one() {
            b.k
        } else {
            b.k * a.k.inverse()
        };
        let key = (a.id, b.id, ratio);
        if let Some(&r) = self.sums.get(&key) {
            return Ok(r.scale(a.k));
        }
        let v = self.top(a.id).max(self.top(b.id)).unwrap();
        let (a0, a1) = self.split(Edge::unit(a.id), v);
        let (b0, b1) = self.split(Edge { id: b.id, k: ratio }, v);
        let low = self.plus(a0, b0, depth + 1)?;
        let high = self.plus(a1, b1, depth + 1)?;
        let r = self.branch(v, low, high)?;
        ensure!(self.sums.len() < LIMIT, "diagram sum limit");
        self.sums.insert(key, r);
        Ok(r.scale(a.k))
    }

    fn times(&mut self, a: Edge, b: Edge, widths: &[Option<u32>], depth: usize) -> Result<Edge> {
        self.charge(1)?;
        if a.id == 0 {
            return Ok(b.scale(a.k));
        }
        if b.id == 0 {
            return Ok(a.scale(b.k));
        }
        ensure!(depth < DEPTH, "diagram recursion limit");
        let key = (a.id.min(b.id), a.id.max(b.id));
        let k = a.k * b.k;
        if let Some(&r) = self.products.get(&key) {
            return Ok(r.scale(k));
        }
        let v = self.top(a.id).max(self.top(b.id)).unwrap();
        let (a0, a1) = self.split(Edge::unit(a.id), v);
        let (b0, b1) = self.split(Edge::unit(b.id), v);
        let mut low = self.times(a0, b0, widths, depth + 1)?;
        let x = self.times(a0, b1, widths, depth + 1)?;
        let y = self.times(a1, b0, widths, depth + 1)?;
        let z = self.times(a1, b1, widths, depth + 1)?;
        let cross = self.plus(x, y, depth + 1)?;
        // For v^2 = C + v B, the product of the two high edges
        // contributes C*z to the low part and B*z to the high part.
        let square = if let Some(&(c, b)) = self.squares.get(&v) {
            let constant = self.times(c, z, widths, depth + 1)?;
            low = self.plus(low, constant, depth + 1)?;
            self.times(b, z, widths, depth + 1)?
        } else if widths[v as usize] == Some(1) {
            z
        } else {
            self.shifted(v, Edge::zero(), z, widths, depth)?
        };
        let high = self.plus(cross, square, depth + 1)?;
        let r = self.shifted(v, low, high, widths, depth)?;
        ensure!(self.products.len() < LIMIT, "diagram product limit");
        self.products.insert(key, r);
        Ok(r.scale(k))
    }

    // Sort by descending variable priority, then factor common prefixes.
    // Defining polynomials were already evaluated in allocation order.
    fn build(&mut self, p: &Poly, widths: &[Option<u32>]) -> Result<Edge> {
        let mut terms: Vec<_> = p.iter().map(|(m, &k)| (m.as_slice(), k)).collect();
        terms.sort_unstable_by(|a, b| a.0.iter().rev().cmp(b.0.iter().rev()));
        self.fold(&mut terms, widths)
    }

    fn fold(&mut self, mut terms: &mut [(&[u32], F)], widths: &[Option<u32>]) -> Result<Edge> {
        self.charge(1 + terms.len())?;
        let mut out = Edge::zero();
        if let Some((m, k)) = terms.first()
            && m.is_empty()
        {
            out = Edge::constant(*k);
            terms = &mut terms[1..];
        }
        while !terms.is_empty() {
            let v = *terms[0].0.last().unwrap();
            let n = terms.partition_point(|(m, _)| m.last() == Some(&v));
            let (group, rest) = terms.split_at_mut(n);
            for (m, _) in &mut *group {
                *m = &m[..m.len() - 1];
            }
            let h = self.fold(group, widths)?;
            let x = if let Some(&e) = self.values.get(&v) {
                e
            } else {
                self.branch(v, Edge::zero(), Edge::unit(0))?
            };
            let term = self.times(x, h, widths, 0)?;
            out = self.plus(out, term, 0)?;
            terms = rest;
        }
        Ok(out)
    }
}

pub(super) fn zero(ring: &mut Ring, residual: &Poly) -> Result<bool> {
    let mut graph = Diagram {
        fuel: ring.fuel,
        ..Default::default()
    };
    let mut pending = BTreeSet::new();
    let mut needed = BTreeSet::new();
    let mut dependencies = |p: &Poly, pending: &mut BTreeSet<u32>| -> Result<()> {
        for m in p.keys() {
            graph.charge(m.len() + 1)?;
            pending.extend(
                m.iter()
                    .filter(|v| ring.definitions.contains_key(v))
                    .copied(),
            );
        }
        Ok(())
    };
    dependencies(residual, &mut pending)?;
    // Definitions mention only earlier variables. Pop newest first so
    // even a deep chain needs no recursion or repeated dependency walk.
    while let Some(v) = pending.pop_last() {
        needed.insert(v);
        dependencies(&ring.definitions[&v], &mut pending)?;
    }
    for v in needed {
        let value = graph.build(&ring.definitions[&v], &ring.widths)?;
        graph.values.insert(v, value);
    }
    let result = graph.build(residual, &ring.widths)?;
    ring.fuel = graph.fuel;
    ring.diagram_checks += 1;
    ring.diagram_nodes += graph.nodes.len();
    Ok(result == Edge::zero())
}

#[cfg(test)]
mod tests;
