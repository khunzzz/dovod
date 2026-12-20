//! Sparse formal polynomials. Boolean inputs alone satisfy x^2=x.
//! When expansion is expensive, give an entire polynomial a fresh name.
//! Exact keys, shared by both sides, preserve the interpretation of a name.
use super::*;
use crate::field::to_biguint;
use std::rc::Rc;

pub(in crate::certificates) mod diagram;

pub(super) type Poly = BTreeMap<Vec<u32>, F>;
const MAX_TERMS: usize = 4096;
const MAX_PRODUCT: usize = 1024;
const MAX_DEGREE: usize = 32;
const MAX_BITS: usize = 128;

pub(super) struct Ring {
    widths: Vec<Option<u32>>,
    named: BTreeMap<Rc<Poly>, u32>,
    definitions: BTreeMap<u32, Rc<Poly>>,
    fuel: usize,
    storage: usize,
    pub(super) diagram_checks: usize,
    pub(super) diagram_nodes: usize,
}

impl Default for Ring {
    fn default() -> Self {
        Self {
            widths: vec![],
            named: BTreeMap::new(),
            definitions: BTreeMap::new(),
            fuel: 8_000_000,
            storage: 262_144,
            diagram_checks: 0,
            diagram_nodes: 0,
        }
    }
}

impl Ring {
    pub(super) fn charge(&mut self, cost: usize) -> Result<()> {
        self.fuel = self
            .fuel
            .checked_sub(cost)
            .ok_or_else(|| eyre!("symbolic work budget exceeded"))?;
        Ok(())
    }

    pub(super) fn retain(&mut self, p: &Poly) -> Result<()> {
        self.storage = self
            .storage
            .checked_sub(p.len())
            .ok_or_else(|| eyre!("symbolic storage limit"))?;
        Ok(())
    }

    pub(super) fn fresh(&mut self, bits: Option<u32>) -> Poly {
        let id = self.widths.len() as u32;
        self.widths.push(bits);
        BTreeMap::from([(vec![id], F::one())])
    }

    pub(super) fn definitions(&self) -> usize {
        self.named.len()
    }

    fn intern(&mut self, p: &Poly) -> Result<Poly> {
        if p.len() == 1 && p.first_key_value().is_some_and(|(m, _)| m.len() <= 1) {
            return Ok(p.clone());
        }
        self.charge(p.len() * 8)?;
        if let Some(&v) = self.named.get(p) {
            return Ok(BTreeMap::from([(vec![v], F::one())]));
        }
        let id = self.widths.len() as u32;
        self.retain(p)?;
        let definition = Rc::new(p.clone());
        self.named.insert(definition.clone(), id);
        self.definitions.insert(id, definition);
        Ok(self.fresh(None))
    }

    pub(super) fn sum(&mut self, out: &mut Poly, p: &Poly, k: F) -> Result<()> {
        self.accumulate(out, p, k)?;
        ensure!(out.len() <= MAX_TERMS, "polynomial support limit");
        Ok(())
    }

    fn accumulate(&mut self, out: &mut Poly, p: &Poly, k: F) -> Result<()> {
        if k.is_zero() {
            return Ok(());
        }
        self.charge(1 + p.len())?;
        for (m, &c) in p {
            add(out, m.clone(), k * c);
        }
        Ok(())
    }

    // Before naming a large product, bound its degree *after* applying
    // b^2=b to shared Boolean inputs. Arbitrary field coordinates,
    // including free parameters and named functions, keep all powers.
    fn high_degree(&mut self, a: &Poly, b: &Poly) -> Result<bool> {
        let mut bits = BTreeSet::new();
        let mut degree = 0;
        for p in [a, b] {
            let mut max = 0;
            for m in p.keys() {
                self.charge(m.len())?;
                let mut ordinary = 0;
                for &id in m {
                    if self.widths[id as usize] == Some(1) {
                        bits.insert(id);
                    } else {
                        ordinary += 1;
                    }
                }
                max = max.max(ordinary);
            }
            degree += max;
        }
        Ok(degree > MAX_DEGREE || bits.len() > MAX_BITS)
    }

    pub(super) fn product(&mut self, out: &mut Poly, a: &Poly, b: &Poly, k: F) -> Result<()> {
        if k.is_zero() || a.is_empty() || b.is_empty() {
            return Ok(());
        }
        for (x, y) in [(a, b), (b, a)] {
            if x.len() == 1
                && let Some(&c) = x.get(&[][..])
            {
                return self.sum(out, y, c * k);
            }
        }
        self.charge(a.len() + b.len())?;
        let (small_a, small_b);
        let (a, b) = if a.len() * b.len() > MAX_PRODUCT || self.high_degree(a, b)? {
            small_a = self.intern(a)?;
            small_b = self.intern(b)?;
            (&small_a, &small_b)
        } else {
            (a, b)
        };
        self.multiply_into(out, a, b, k)?;
        ensure!(out.len() <= MAX_TERMS, "polynomial support limit");
        Ok(())
    }

    fn multiply_into(&mut self, out: &mut Poly, a: &Poly, b: &Poly, k: F) -> Result<()> {
        let degree = |p: &Poly| p.keys().map(Vec::len).max().unwrap_or_default();
        self.charge(a.len() * b.len() * (1 + degree(a) + degree(b)))?;
        for (x, &cx) in a {
            for (y, &cy) in b {
                let mut m = Vec::with_capacity(x.len() + y.len());
                m.extend_from_slice(x);
                m.extend_from_slice(y);
                m.sort_unstable();
                m.dedup_by(|a, b| *a == *b && self.widths[*a as usize] == Some(1));
                add(out, m, k * cx * cy);
            }
        }
        Ok(())
    }

    // Cancel common terms *before* opening any definitions. For the
    // newest remaining name t = D, write P = R + t Q and replace P by
    // R + D Q. D only contains older variables. Each step reduces the
    // highest power of t, without inventing any new names.
    pub(super) fn identical(&mut self, a: &Poly, b: &Poly) -> Result<bool> {
        if a == b {
            return Ok(true);
        }
        if self.definitions.is_empty() {
            return Ok(false);
        }
        let mut p = a.clone();
        self.accumulate(&mut p, b, -F::one())?;
        while !p.is_empty() {
            if p.len() > MAX_TERMS {
                return diagram::zero(self, &p);
            }
            let mut newest = None;
            for m in p.keys() {
                self.charge(1 + m.len())?;
                for &v in m.iter().rev() {
                    if self.definitions.contains_key(&v) {
                        newest = Some(newest.map_or(v, |n: u32| n.max(v)));
                        break;
                    }
                }
            }
            let Some(v) = newest else { return Ok(false) };
            let d = self.definitions[&v].clone();
            let mut q = Poly::new();
            for (mut m, k) in std::mem::take(&mut p) {
                if let Ok(i) = m.binary_search(&v) {
                    m.remove(i);
                    q.insert(m, k);
                } else {
                    p.insert(m, k);
                }
            }
            if q.len() * d.len() > MAX_TERMS || self.high_degree(&q, &d)? {
                // Restore R + v Q before switching representations. The
                // remainder R alone cannot witness the identity.
                for (mut m, k) in q {
                    m.push(v);
                    m.sort_unstable();
                    p.insert(m, k);
                }
                return diagram::zero(self, &p);
            }
            self.multiply_into(&mut p, &q, &d, F::one())?;
        }
        Ok(true)
    }

    pub(super) fn in_range(&mut self, p: &Poly, bits: u32) -> Result<bool> {
        if p.is_empty() {
            return Ok(true);
        }
        if p.len() == 1
            && let Some((m, &k)) = p.first_key_value()
        {
            if m.is_empty() {
                return Ok(to_biguint(k).bits() <= u64::from(bits));
            }
            if let &[v] = m.as_slice()
                && k == F::one()
                && self.widths[v as usize].is_some_and(|n| n <= bits)
            {
                return Ok(true);
            }
        }
        // In a field an idempotent is either zero or one.
        let mut square = Poly::new();
        self.product(&mut square, p, p, F::one())?;
        self.identical(&square, p)
    }
}
