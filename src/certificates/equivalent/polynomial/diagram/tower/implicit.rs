//! Recover a monic relation by following scalar definitions from a trial wire.
//! The trial variable is never reused as a reduced root. This keeps memoized
//! products valid, even across a failed trial or a nested extension.
use super::*;
use std::collections::VecDeque;

mod reduce;

const DEGREE: usize = 64;

// A compiler may collect hundreds of products in one output row.
// Keep such circuits out of the general local portfolio. This mode
// accepts only pure arithmetic (with optional opaque hint calls).
pub(in crate::certificates) fn wide_arithmetic(c: &Circuit<F>) -> bool {
    if c.opcodes.len() > MAX_ROWS {
        return false;
    }
    let mut total = 0;
    for op in &c.opcodes {
        match op {
            Opcode::AssertZero(e) => {
                let n = e.mul_terms.len() + e.linear_combinations.len();
                total += n;
                if n > 512 || total > 65_536 {
                    return false;
                }
            }
            Opcode::BrilligCall { .. } => {}
            _ => return false,
        }
    }
    true
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(in crate::certificates) struct Block {
    root: u32,
    definitions: Vec<usize>,
    relation: usize,
    outputs: Vec<usize>,
    // Some([]) requests only multiplicity removal. None preserves v11.
    #[serde(default, skip_serializing_if = "Option::is_none")]
    reduce: Option<Vec<usize>>,
}

impl Block {
    pub(in crate::certificates) fn refined(&self) -> bool {
        self.reduce.is_some()
    }

    pub(in crate::certificates) fn len(&self) -> usize {
        self.definitions.len() + self.outputs.len() + 1 + self.reduce.as_ref().map_or(0, Vec::len)
    }
}

fn row(c: &Circuit<F>, id: usize) -> Result<&Expression<F>> {
    match c.opcodes.get(id) {
        Some(Opcode::AssertZero(e)) => Ok(e),
        _ => bail!("expected monic arithmetic row E{id}"),
    }
}

impl State {
    fn variable(&mut self, w: Witness) -> Result<u32> {
        ensure!(!self.values.contains_key(&w), "repeated monic variable");
        let v = self.widths.len() as u32;
        self.widths.push(None);
        let edge = self.graph.branch(v, Edge::zero(), Edge::unit(0))?;
        self.values.insert(w, vec![edge]);
        Ok(v)
    }

    fn relation(&mut self, e: &Expression<F>, v: u32) -> Result<Option<Vec<Edge>>> {
        self.graph
            .charge(1 + e.linear_combinations.len() + e.mul_terms.len())?;
        if e.linear_combinations
            .iter()
            .any(|(_, x)| !self.values.contains_key(x))
            || e.mul_terms
                .iter()
                .any(|(_, x, y)| !self.values.contains_key(x) || !self.values.contains_key(y))
        {
            return Ok(None);
        }
        let (_, _, mut r) = self.coefficients(e, None)?;
        let mut coeff = vec![];
        while self.graph.top(r.id) == Some(v) {
            if coeff.len() == DEGREE {
                return Ok(None);
            }
            let (low, high) = self.graph.split(r, v);
            coeff.push(low);
            r = high;
        }
        // A nonconstant leading coefficient might vanish on a valid input.
        if coeff.is_empty() || r.id != 0 || r.k.is_zero() {
            return Ok(None);
        }
        let scale = -r.k.inverse();
        for x in &mut coeff {
            *x = x.scale(scale);
        }
        Ok(Some(coeff))
    }

    fn define(&mut self, c: &Circuit<F>, id: usize) -> Result<Witness> {
        self.extend(row(c, id)?, false)?
            .ok_or_else(|| eyre!("invalid monic definition E{id}"))
    }

    fn install(
        &mut self,
        c: &Circuit<F>,
        root: Witness,
        defs: &[usize],
        trial: Vec<Witness>,
        coeff: Vec<Edge>,
    ) -> Result<Vec<Witness>> {
        self.values.remove(&root);
        for w in trial {
            self.values.remove(&w);
        }
        if let [value] = coeff.as_slice() {
            self.values.insert(root, vec![*value]);
        } else {
            let v = self.variable(root)?;
            if let [a, b] = coeff.as_slice() {
                self.graph.squares.insert(v, (*a, *b));
            } else {
                self.graph.powers.insert(v, coeff);
            }
        }
        defs.iter().map(|&id| self.define(c, id)).collect()
    }
}

pub(in crate::certificates) fn check(
    c: &Circuit<F>,
    known: &BTreeSet<Witness>,
    plan: &[Block],
) -> Result<Facts> {
    let n = c.opcodes.len();
    ensure!(
        !plan.is_empty() && plan.iter().map(Block::len).sum::<usize>() <= n,
        "invalid monic plan length"
    );
    let mut seen = BTreeSet::new();
    let mut state = State::new(c, known, true)?;
    let mut wires = vec![];
    for block in plan {
        for &id in block
            .definitions
            .iter()
            .chain([&block.relation])
            .chain(&block.outputs)
            .chain(block.reduce.iter().flatten())
        {
            ensure!(seen.insert(id), "duplicate monic row");
        }
        let root = Witness(block.root);
        let v = state.variable(root)?;
        let trial = block
            .definitions
            .iter()
            .map(|&id| state.define(c, id))
            .collect::<Result<Vec<_>>>()?;
        let coeff = state
            .relation(row(c, block.relation)?, v)?
            .filter(|f| f.len() >= 2)
            .ok_or_else(|| eyre!("invalid monic relation"))?;
        let mut assigned = state.install(c, root, &block.definitions, trial, coeff)?;
        for &id in &block.outputs {
            assigned.push(state.define(c, id)?);
        }
        if let Some(rows) = &block.reduce {
            let (coeff, used) = state
                .reduce(c, root, rows.iter().copied())?
                .ok_or_else(|| eyre!("no reduction"))?;
            ensure!(&used == rows, "unused reduction row");
            let defs: Vec<_> = block
                .definitions
                .iter()
                .chain(&block.outputs)
                .copied()
                .collect();
            assigned = state.install(c, root, &defs, assigned, coeff)?;
            assigned.push(root);
        }
        wires.extend(assigned.into_iter().filter(|&w| state.shared_only(w)));
    }
    ensure!(!wires.is_empty(), "no monic consequence");
    Ok(Facts {
        wires,
        roots: plan.len(),
        nodes: state.graph.nodes.len(),
    })
}

fn notify(
    queue: &mut VecDeque<usize>,
    index: &OpcodeIndex,
    w: Witness,
    state: &mut State,
) -> Result<()> {
    let sites = index.sites(signal_for(w));
    state.graph.charge(1 + sites.len())?;
    queue.extend(sites);
    Ok(())
}

// Only discovery uses the adjacency index. A candidate block must close
// before its variable can be used as a coefficient by a later block.
pub(in crate::certificates) fn find(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    known: &BTreeSet<Witness>,
) -> Result<Vec<Block>> {
    let mut state = State::new(c, known, true)?;
    let mut plan = vec![];
    let mut candidates = BTreeSet::new();
    for op in &c.opcodes {
        if let Opcode::AssertZero(e) = op {
            for &(_, x, y) in &e.mul_terms {
                if !known.contains(&x) && !known.contains(&y) {
                    candidates.extend([x, y]);
                    ensure!(candidates.len() <= MAX_ROWS, "too many monic candidates");
                }
            }
        }
    }
    let mut used = BTreeSet::new();
    for root in candidates {
        if state.values.contains_key(&root) {
            continue;
        }
        let v = state.variable(root)?;
        let mut queue = VecDeque::new();
        notify(&mut queue, index, root, &mut state)?;
        let mut trial = vec![];
        let mut definitions = vec![];
        let mut relation = None;
        let mut outputs = vec![];
        let mut assigned = vec![];
        let mut extra = BTreeSet::new();
        while let Some(id) = queue.pop_front() {
            let Opcode::AssertZero(e) = &c.opcodes[id] else {
                continue;
            };
            if used.contains(&id) {
                continue;
            }
            if let Some(w) = state.extend(e, false)? {
                if relation.is_none() {
                    definitions.push(id);
                    trial.push(w);
                } else {
                    outputs.push(id);
                    assigned.push(w);
                }
                used.insert(id);
                notify(&mut queue, index, w, &mut state)?;
            } else if relation.is_none()
                && let Some(coeff) = state.relation(e, v)?
                && coeff.len() >= 2
            {
                assigned =
                    state.install(c, root, &definitions, std::mem::take(&mut trial), coeff)?;
                used.insert(id);
                relation = Some(id);
            } else {
                extra.insert(id);
            }
        }
        if let Some(relation) = relation {
            let mut reduce = None;
            if let Some((coeff, ids)) =
                state.reduce(c, root, extra.into_iter().filter(|id| !used.contains(id)))?
            {
                let defs: Vec<_> = definitions.iter().chain(&outputs).copied().collect();
                state.install(c, root, &defs, assigned, coeff)?;
                used.extend(ids.iter().copied());
                reduce = Some(ids);
            }
            plan.push(Block {
                reduce,
                root: root.0,
                definitions,
                relation,
                outputs,
            });
        } else {
            state.values.remove(&root);
            for w in trial {
                state.values.remove(&w);
            }
            for id in definitions {
                used.remove(&id);
            }
        }
    }
    ensure!(!plan.is_empty(), "no monic relation");
    Ok(plan)
}
