//! Uniqueness under a triangular family of quadratic equations.
//!
//! Each admitted row has exactly one new witness. A scalar linear pivot
//! defines it, whereas a scalar quadratic pivot creates a *formal* root.
//! Only values independent of every such root are exported. No root is
//! selected, and solvability of any of the rows is not required.
use super::*;
use crate::translate::{OpcodeIndex, Worklist, signal_for};

pub(in crate::certificates) mod implicit;

const MAX_ROWS: usize = 8192;
const BUDGET: usize = 1_000_000;

struct State {
    graph: Diagram,
    values: BTreeMap<Witness, Vec<Edge>>,
    widths: Vec<Option<u32>>,
    shared: u32,
}

pub(in crate::certificates) struct Facts {
    pub(in crate::certificates) wires: Vec<Witness>,
    pub(in crate::certificates) roots: usize,
    pub(in crate::certificates) nodes: usize,
}

impl State {
    fn new(c: &Circuit<F>, known: &BTreeSet<Witness>, implicit: bool) -> Result<Self> {
        ensure!(
            known.len() <= MAX_ROWS && c.opcodes.len() <= MAX_ROWS,
            "quadratic tower size limit"
        );
        let mut bits = BTreeSet::new();
        let mut candidate = false;
        let width = if implicit && implicit::wide_arithmetic(c) {
            512
        } else {
            256
        };
        for op in &c.opcodes {
            match op {
                Opcode::AssertZero(e) => {
                    ensure!(
                        e.mul_terms.len() + e.linear_combinations.len() <= width,
                        "wide tower row"
                    );
                    candidate |= e.mul_terms.iter().any(|&(k, x, y)| {
                        (x == y || implicit)
                            && !k.is_zero()
                            && !known.contains(&x)
                            && !known.contains(&y)
                    });
                }
                Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                    input: FunctionInput::Witness(w),
                    num_bits: 1,
                }) => {
                    bits.insert(*w);
                }
                _ => {}
            }
        }
        ensure!(candidate, "no quadratic pivot");
        let mut graph = Diagram {
            fuel: BUDGET,
            ..Default::default()
        };
        let mut values = BTreeMap::new();
        let mut widths = Vec::new();
        for &w in known {
            let v = widths.len() as u32;
            widths.push(bits.contains(&w).then_some(1));
            values.insert(w, vec![graph.branch(v, Edge::zero(), Edge::unit(0))?]);
        }
        Ok(Self {
            graph,
            values,
            widths,
            shared: known.len() as u32,
        })
    }

    // Keep a product factored until addition forces expansion. When two
    // factors have the same highest root, multiply just those factors and
    // reconsider the leading root of the result. Each merge removes a
    // factor. Distinct indices are never assumed algebraically independent.
    fn product(&mut self, x: Witness, y: Witness, scale: F) -> Result<Vec<Edge>> {
        let a = &self.values[&x];
        let b = &self.values[&y];
        self.graph.charge(a.len() + b.len())?;
        let mut roots = BTreeMap::new();
        let mut out = vec![];
        for &factor in a.iter().chain(b) {
            let mut f = factor;
            loop {
                if f.k.is_zero() {
                    return Ok(vec![Edge::zero()]);
                }
                let Some(v) = self.graph.top(f.id).filter(|v| *v >= self.shared) else {
                    out.push(f);
                    break;
                };
                let Some(other) = roots.remove(&v) else {
                    roots.insert(v, f);
                    break;
                };
                f = self.graph.times(f, other, &self.widths, 0)?;
            }
        }
        out.extend(roots.into_values());
        out[0] = out[0].scale(scale);
        Ok(out)
    }

    fn expand(&mut self, w: Witness) -> Result<Edge> {
        let factors = &self.values[&w];
        let mut out = factors[0];
        for &f in &factors[1..] {
            out = self.graph.times(out, f, &self.widths, 0)?;
        }
        Ok(out)
    }

    fn extend(&mut self, e: &Expression<F>, quadratic: bool) -> Result<Option<Witness>> {
        self.graph
            .charge(1 + e.mul_terms.len() + e.linear_combinations.len())?;
        let mut unknowns = e
            .linear_combinations
            .iter()
            .map(|&(_, w)| w)
            .chain(e.mul_terms.iter().flat_map(|&(_, x, y)| [x, y]))
            .filter(|w| !self.values.contains_key(w));
        let Some(w) = unknowns.next() else {
            return Ok(None);
        };
        if unknowns.any(|v| v != w) {
            return Ok(None);
        }
        if e.q_c.is_zero()
            && let &[(s, x, y)] = e.mul_terms.as_slice()
            && let &[(k, z)] = e.linear_combinations.as_slice()
            && w == z
            && x != w
            && y != w
            && !k.is_zero()
            && !s.is_zero()
        {
            let factors = self.product(x, y, -s * k.inverse())?;
            self.values.insert(w, factors);
            return Ok(Some(w));
        }

        let (k, l, p) = self.coefficients(e, Some(w))?;
        if !quadratic && !k.is_zero() {
            return Ok(None);
        }
        let value = if k.is_zero() {
            if l.id != 0 || l.k.is_zero() {
                return Ok(None);
            }
            p.scale(-l.k.inverse())
        } else {
            let v = self.widths.len() as u32;
            let scale = -k.inverse();
            self.widths.push(None);
            self.graph
                .squares
                .insert(v, (p.scale(scale), l.scale(scale)));
            self.graph.branch(v, Edge::zero(), Edge::unit(0))?
        };
        self.values.insert(w, vec![value]);
        Ok(Some(w))
    }

    fn coefficients(&mut self, e: &Expression<F>, w: Option<Witness>) -> Result<(F, Edge, Edge)> {
        // Reconstruct k*w^2 + l*w + p, accumulating repeated terms.
        let mut k = F::zero();
        let mut l = Edge::zero();
        let mut p = Edge::constant(e.q_c);
        for &(s, x) in &e.linear_combinations {
            if Some(x) == w {
                l = self.graph.plus(l, Edge::constant(s), 0)?;
            } else {
                let term = self.expand(x)?;
                p = self.graph.plus(p, term.scale(s), 0)?;
            }
        }
        for &(s, x, y) in &e.mul_terms {
            match (Some(x) == w, Some(y) == w) {
                (true, true) => k += s,
                (true, false) | (false, true) => {
                    let term = self.expand(if Some(x) == w { y } else { x })?;
                    l = self.graph.plus(l, term.scale(s), 0)?;
                }
                (false, false) => {
                    let a = self.expand(x)?;
                    let b = self.expand(y)?;
                    let term = self.graph.times(a, b, &self.widths, 0)?;
                    p = self.graph.plus(p, term.scale(s), 0)?;
                }
            }
        }
        Ok((k, l, p))
    }

    fn shared_only(&self, w: Witness) -> bool {
        // Every root has a larger index than every shared coordinate.
        // Along an edge the index can only decrease or stay the same.
        self.values[&w]
            .iter()
            .all(|e| self.graph.top(e.id) < Some(self.shared))
    }
}

// Untrusted discovery. Emit just the IDs of the successful ACIR rows.
pub(in crate::certificates) fn find(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    known: &BTreeSet<Witness>,
) -> Result<Vec<usize>> {
    let mut state = State::new(c, known, false)?;
    let mut queue = Worklist::new(index, c.opcodes.len());
    let mut rows = vec![];
    let mut end = 0;
    while let Some(id) = queue.pop() {
        let Opcode::AssertZero(e) = &c.opcodes[id] else {
            continue;
        };
        if let Some(w) = state.extend(e, true)? {
            rows.push(id);
            if !state.graph.squares.is_empty() && state.shared_only(w) {
                end = rows.len();
            }
            queue.notify(signal_for(w));
        }
    }
    ensure!(end > 0, "no root-independent consequence");
    rows.truncate(end);
    Ok(rows)
}

pub(in crate::certificates) fn check(
    c: &Circuit<F>,
    known: &BTreeSet<Witness>,
    rows: &[usize],
) -> Result<Facts> {
    ensure!(
        !rows.is_empty() && rows.len() <= c.opcodes.len(),
        "invalid tower length"
    );
    let mut state = State::new(c, known, false)?;
    let mut wires = vec![];
    for (i, &id) in rows.iter().enumerate() {
        let Some(Opcode::AssertZero(e)) = c.opcodes.get(id) else {
            bail!("expected arithmetic tower row")
        };
        let w = state
            .extend(e, true)?
            .ok_or_else(|| eyre!("invalid tower pivot E{id}"))?;
        if state.shared_only(w) {
            wires.push(w);
        } else {
            ensure!(i + 1 < rows.len(), "trailing dependent tower row");
        }
    }
    let roots = state.graph.squares.len();
    ensure!(roots > 0 && !wires.is_empty(), "no tower conclusion");
    Ok(Facts {
        wires,
        roots,
        nodes: state.graph.nodes.len(),
    })
}

pub(crate) fn tower_consequences(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    determined: &BTreeSet<usize>,
) -> Vec<Witness> {
    if c.opcodes.len() > MAX_ROWS || determined.len() > MAX_ROWS {
        return vec![];
    }
    let known = determined
        .iter()
        .filter_map(|s| {
            s.checked_sub(1)
                .and_then(|i| u32::try_from(i).ok())
                .map(Witness)
        })
        .collect();
    let mut wires = find(c, index, &known)
        .and_then(|rows| check(c, &known, &rows))
        .map_or_else(|_| vec![], |facts| facts.wires);
    if let Ok(plan) = implicit::find(c, index, &known)
        && let Ok(facts) = implicit::check(c, &known, &plan)
    {
        wires.extend(facts.wires);
        wires.sort_unstable();
        wires.dedup();
    }
    wires
}
