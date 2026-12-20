//! Composable uniqueness proofs. Replay reconstructs the ACIR equations
//! and checks any proposed linear combination before admitting a fact.
use super::{
    auto::Trace,
    command::{Claim, read},
    math,
    statement::decode_bounded,
};
use crate::{
    cli::CliFixedMode,
    translate::{
        OpcodeIndex, RankBudget, Worklist,
        guarded::{Facts, pair},
        signal_for,
    },
    weighted::MAX_BYTES,
};
use acir::{
    AcirField, FieldElement as F,
    circuit::{
        Circuit, Opcode,
        opcodes::{BlackBoxFuncCall, FunctionInput},
    },
    native_types::Witness,
};
use color_eyre::eyre::{Result, bail, ensure, eyre};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet, HashSet},
    path::Path,
};

mod combination;
mod division;
mod graph;
mod indicator;
mod joint;
mod memory;
mod partition;
pub(crate) use partition::partition_consequences;
mod pivot;
mod scan;
mod shared;
mod sparse;
mod tree;
pub(crate) use graph::FunctionProofs;
pub(super) use graph::{Graph, ReferenceArgs, function_proof, load, order, reference, run};
pub(crate) use scan::ScanProofs;
pub(crate) use shared::LIMIT as SCAN_LIMIT;
pub(super) use shared::{LocalRef, Report};

// Preserve the array encoding of all v1-v3 steps. A v4 combination
// explicitly supplies the nonzero weights of its original ACIR rows.
#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(untagged, deny_unknown_fields)]
pub(in crate::certificates) enum Step {
    Block(Vec<usize>),
    AffineTree { affine_tree: Vec<usize> },
    SparseRank { sparse_rank: sparse::Ranges },
    Division { division: usize },
    Indicator { indicator: usize },
    Partition { partition: Vec<u32> },
    QuadraticTower { quadratic_tower: Vec<usize> },
    Pivot { pivot: usize },
    Gap { gap: usize },
    Digits { digits: Vec<(usize, String)> },
    Canonical { canonical: usize },
    Forward { forward: usize },
    Joint { joint: joint::Sources },
    Combination { combination: Vec<(usize, String)> },
}
impl Step {
    fn needs_v10(&self) -> bool {
        matches!(self, Self::QuadraticTower { .. })
    }

    fn needs_v9(&self) -> bool {
        matches!(self, Self::Partition { .. })
    }
    fn needs_v8(&self) -> bool {
        matches!(
            self,
            Self::Digits { .. } | Self::Canonical { .. } | Self::Gap { .. } | Self::Forward { .. }
        )
    }
}
type Steps = Vec<Step>;

#[derive(Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct LocalProof<S = Steps> {
    pub(super) schema: String,
    artifact_sha256: String,
    program: usize,
    circuit: usize,
    fixed: String,
    witness: u32,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    dependencies: Vec<(usize, S)>,
    pub(super) steps: S,
}

#[derive(Clone, Default)]
struct Known {
    memory: memory::State,
    wires: BTreeSet<Witness>,
    products: BTreeSet<(Witness, Witness)>,
}

// The producer chooses opcode IDs, not premises or conclusions. Replay
// re-derives structural facts from the artifact and checks each supplied ID
// against its own prefix. No Brillig result is a proof of a value.
fn mixed_step(
    c: &Circuit<F>,
    id: usize,
    facts: &Facts,
    known: &mut Known,
    trace: Option<&Trace>,
) -> Option<Vec<Witness>> {
    let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
        return None;
    };
    let has = |w| known.wires.contains(&w);
    if let Some(z) = facts.zero_output(id, has) {
        known.wires.insert(z);
        if let Some(t) = trace {
            math::equation(t, c, id);
            t.log(
                4,
                "zero-test",
                format_args!("E{id} + zero-product rule => Δw{} = 0", z.0),
            );
        }
        return Some(vec![z]);
    }
    if let Some((b, q, r)) = facts.gated(e, has) {
        let mut wake = vec![];
        for w in [q, r] {
            if known.products.insert(pair(b, w)) {
                wake.push(w);
            }
        }
        if !wake.is_empty() {
            if let Some(t) = trace {
                math::equation(t, c, id);
                t.log(
                    4,
                    "gated",
                    format_args!(
                        "E{id} + bit/range bounds => Δ(w{}*w{}) = Δ(w{}*w{}) = 0",
                        b.0, q.0, b.0, r.0
                    ),
                );
            }
            return Some(wake);
        }
    }
    if let Some(row) = residual(c, id, known)
        && let &[(q, k), (r, l)] = row.as_slice()
        && (facts.split(q, k, r, l, None) || facts.split(r, l, q, k, None))
    {
        known.wires.extend([q, r]);
        if let Some(t) = trace {
            math::equation(t, c, id);
            t.log(
                4,
                "split",
                format_args!("E{id} + range bounds => Δw{} = Δw{} = 0", q.0, r.0),
            );
        }
        return Some(vec![q, r]);
    }
    None
}

/// In the difference of two solutions constants, determined summands and
/// products of determined factors vanish. An unknown factor is never divided
/// out. Accumulate repeated columns before testing rank.
fn residual(c: &Circuit<F>, id: usize, known: &Known) -> Option<Vec<(Witness, F)>> {
    let Opcode::AssertZero(e) = c.opcodes.get(id)? else {
        return None;
    };
    if e.mul_terms.iter().any(|(k, x, y)| {
        !(k.is_zero()
            || known.wires.contains(x) && known.wires.contains(y)
            || known.products.contains(&pair(*x, *y)))
    }) {
        return None;
    }
    let mut terms = BTreeMap::new();
    for &(k, w) in &e.linear_combinations {
        if !known.wires.contains(&w) {
            *terms.entry(w).or_insert(F::zero()) += k;
        }
    }
    Some(terms.into_iter().filter(|(_, k)| !k.is_zero()).collect())
}

struct Context<'a> {
    goals: &'a BTreeSet<Witness>,
    c: &'a Circuit<F>,
    facts: Option<Facts>,
    bounds: division::Bounds,
    indicators: std::cell::OnceCell<indicator::Indicators>,
    pivots: pivot::Plan<'a>,
    defer_pivots: bool,
    memory: memory::Plan,
    graph: &'a Graph,
    calls: Option<joint::Calls<'a>>,
    nonzero: BTreeMap<Witness, usize>,
}

// Only forward implications. A literal zero mask and identical XOR operands
// determine the output even if the remaining input itself can vary.
fn bitwise_step(
    op: &BlackBoxFuncCall<F>,
    id: usize,
    known: &mut Known,
    trace: Option<&Trace>,
) -> Option<Vec<Witness>> {
    let zero = FunctionInput::Constant(F::zero());
    let (a, b, w, width, cancels) = match *op {
        BlackBoxFuncCall::AND {
            lhs,
            rhs,
            output,
            num_bits,
        } => (lhs, rhs, output, num_bits, lhs == zero || rhs == zero),
        BlackBoxFuncCall::XOR {
            lhs,
            rhs,
            output,
            num_bits,
        } => (lhs, rhs, output, num_bits, lhs == rhs),
        _ => return None,
    };
    if !(1..F::max_num_bits()).contains(&width) || known.wires.contains(&w) {
        return None;
    }
    let fixed = |arg| match arg {
        FunctionInput::Constant(_) => true,
        FunctionInput::Witness(x) => known.wires.contains(&x),
    };
    if !(cancels || fixed(a) && fixed(b)) {
        return None;
    }
    known.wires.insert(w);
    if let Some(t) = trace {
        let reason = if cancels {
            "zero output"
        } else {
            "equal operands across copies"
        };
        t.log(
            4,
            "bitwise",
            format_args!("E{id} {}({a:?},{b:?}) {reason} => Δw{} = 0", op.name(), w.0),
        );
    }
    Some(vec![w])
}

impl Context<'_> {
    fn indicators(&self) -> &indicator::Indicators {
        self.indicators
            .get_or_init(|| indicator::Indicators::new(self.c))
    }

    fn special(&self, id: usize, known: &mut Known, trace: Option<&Trace>) -> Option<Vec<Witness>> {
        match self.c.opcodes.get(id)? {
            Opcode::MemoryInit { .. } | Opcode::MemoryOp { .. } => {
                self.memory.step(self.c, id, known, trace)
            }
            Opcode::Call { .. } => self.graph.apply(&self.c.opcodes[id], id, known, trace),
            Opcode::BlackBoxFuncCall(op) => bitwise_step(op, id, known, trace),
            Opcode::AssertZero(e) => {
                if let Some(facts) = &self.facts
                    && let Some(wake) = mixed_step(self.c, id, facts, known, trace)
                {
                    return Some(wake);
                }
                // k*d*q + L = 0. Only cancel d if a separate ACIR fact
                // excludes zero and d and all terms of L agree in both copies.
                let &[(k, x, y)] = e.mul_terms.as_slice() else {
                    return None;
                };
                let (d, q) = if known.wires.contains(&x) {
                    (x, y)
                } else {
                    (y, x)
                };
                let &reason = self.nonzero.get(&d)?;
                if k.is_zero()
                    || !known.wires.contains(&d)
                    || known.wires.contains(&q)
                    || !e
                        .linear_combinations
                        .iter()
                        .all(|(_, w)| known.wires.contains(w))
                {
                    return None;
                }
                known.wires.insert(q);
                if let Some(t) = trace {
                    math::equation(t, self.c, id);
                    t.log(
                        4,
                        "divide",
                        format_args!("E{reason} => w{} != 0; E{id} => Δw{} = 0", d.0, q.0),
                    );
                }
                Some(vec![q])
            }
            _ => None,
        }
    }
}

// A positional expansion often feeds hundreds of arithmetic definitions.
// Replay a single ordered sweep. No dependency or new equality is taken
// from the supplied count. The count is only a checked postcondition.
fn sweep_budget(c: &Circuit<F>) -> usize {
    let cost: usize = c
        .opcodes
        .iter()
        .map(|op| match op {
            Opcode::AssertZero(e) => 1 + e.linear_combinations.len() + e.mul_terms.len(),
            _ => 1,
        })
        .sum();
    2_000_000 / cost.max(1)
}

fn forward(c: &Circuit<F>, known: &mut Known) -> Vec<Witness> {
    let mut wires = vec![];
    for id in 0..c.opcodes.len() {
        if let Some(row) = residual(c, id, known)
            && let &[(w, _)] = row.as_slice()
        {
            known.wires.insert(w);
            wires.push(w);
        }
    }
    wires
}

/// Static analysis supplies only equalities already established for this
/// input policy. Independently reconstruct every proposed combination before
/// releasing any new wires. No serialization or construction of a proof DAG.
pub(crate) fn packing_consequences(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    determined: &BTreeSet<usize>,
    fuel: &mut usize,
) -> Vec<Witness> {
    let mut result = Vec::new();
    if c.opcodes.len() > 300_000
        || c.opcodes
            .iter()
            .any(|op| matches!(op, Opcode::AssertZero(e) if !local_width(e)))
    {
        *fuel = 0;
        return result;
    }
    let mut known = Known {
        wires: determined
            .iter()
            .filter_map(|s| {
                s.checked_sub(1)
                    .and_then(|i| u32::try_from(i).ok())
                    .map(Witness)
            })
            .collect(),
        ..Default::default()
    };
    let bounds = division::Bounds::new(c);
    let pivots = pivot::Plan::new(index);
    for (id, op) in c.opcodes.iter().enumerate() {
        if matches!(op, Opcode::AssertZero(e) if e.linear_combinations.len() >= 32)
            && let Some(wires) = pivots.canonical(c, &bounds, id, &known, fuel)
        {
            known.wires.extend(&wires);
            result.extend(wires);
        }
    }
    for (_, step) in combination::digits::find(c, &known, &bounds, fuel) {
        if let Step::Digits { digits } = step
            && let Ok(wires) = combination::digits::check(c, &known, &bounds, &digits, None)
        {
            result.extend(wires);
        }
    }
    result
}

fn local_width(e: &acir::native_types::Expression<F>) -> bool {
    e.mul_terms.len() + e.linear_combinations.len() <= 64
        || (e.mul_terms.is_empty() && e.linear_combinations.len() <= 256)
}

fn schedule(ctx: &Context<'_>, mut known: Known, index: &OpcodeIndex) -> Steps {
    let c = ctx.c;
    let mut tower_attempted = false;
    let mut use_pivots = !ctx.defer_pivots;
    let mut use_packing = false;
    let mut advance = false;
    let mut digits_fuel = 2_000_000;
    let mut pending: BTreeSet<_> = ctx.goals.difference(&known.wires).copied().collect();
    let mut work = Worklist::new(index, c.opcodes.len());
    let mut used = vec![false; c.opcodes.len()];
    let mut pairs = tree::Pairs::new();
    let mut tree_dirty = false;
    let mut tree_fuel = 2_000_000;
    let mut sparse_fuel = RankBudget::new(sparse::BUDGET);
    let mut pivot_fuel = pivot::BUDGET;
    let mut gap_fuel = pivot::BUDGET;
    let mut partition_fuel = partition::BUDGET;
    let mut prefix_fuel = pivot::PREFIX_BUDGET;
    let mut forward_fuel = sweep_budget(c);
    let mut steps = Vec::new();
    let mut fuel = 2_000_000;
    while !pending.is_empty() {
        if advance {
            advance = false;
            forward_fuel -= 1;
            let wires = forward(c, &mut known);
            if !wires.is_empty() {
                steps.push(Step::Forward {
                    forward: wires.len(),
                });
                for w in wires {
                    work.notify(signal_for(w));
                    pending.remove(&w);
                }
                continue;
            }
        }
        let Some(id) = work.pop() else {
            // Deleting vertices alone cannot introduce a new cycle. Only
            // revisit the graph when a new binary residual has appeared.
            if tree_dirty {
                tree_dirty = false;
                let components = tree::find(&pairs, &known, &mut tree_fuel);
                if !components.is_empty() {
                    for (affine_tree, wires) in components {
                        for &row in &affine_tree {
                            used[row] = true;
                        }
                        steps.push(Step::AffineTree { affine_tree });
                        for w in wires {
                            known.wires.insert(w);
                            pending.remove(&w);
                            work.notify(signal_for(w));
                        }
                        if pending.is_empty() {
                            break;
                        }
                    }
                    continue;
                }
            }
            if c.opcodes.len() > combination::MAX_SOURCES && sparse_fuel.remaining > 0 {
                let blocks = sparse::find(c, index, &known, &mut sparse_fuel);
                if !blocks.is_empty() {
                    for (sparse_rank, wires) in blocks {
                        steps.push(Step::SparseRank { sparse_rank });
                        for w in wires {
                            known.wires.insert(w);
                            pending.remove(&w);
                            work.notify(signal_for(w));
                        }
                        if pending.is_empty() {
                            break;
                        }
                    }
                    continue;
                }
            }
            let mut found = if fuel == 0 {
                Vec::new()
            } else {
                combination::find(c, &known, &pending, &mut fuel)
            };
            if found.is_empty()
                && fuel > 0
                && let Some(calls) = &ctx.calls
            {
                found = calls.find(&mut known, &pending, &mut fuel);
            }
            if found.is_empty() {
                // Preserve previously sufficient return prefixes, including
                // their schema. Only try the extra rules on unresolved goals.
                if !use_pivots
                    && c.opcodes
                        .iter()
                        .any(|op| matches!(op, Opcode::AssertZero(e) if !e.mul_terms.is_empty()))
                {
                    use_pivots = true;
                    work = Worklist::new(index, c.opcodes.len());
                    continue;
                }
                if !ctx.bounds.is_empty() {
                    if !use_packing {
                        use_packing = true;
                        work = Worklist::new(index, c.opcodes.len());
                        continue;
                    }
                    if digits_fuel > 0 {
                        let groups =
                            combination::digits::find(c, &known, &ctx.bounds, &mut digits_fuel);
                        if !groups.is_empty() {
                            advance = forward_fuel > 0;
                            for (wires, step) in groups {
                                steps.push(step);
                                for w in wires {
                                    known.wires.insert(w);
                                    pending.remove(&w);
                                    work.notify(signal_for(w));
                                }
                                if pending.is_empty() {
                                    break;
                                }
                            }
                            continue;
                        }
                    }
                    if partition_fuel > 0
                        && let Some((partition, wires)) =
                            partition::find(c, &ctx.bounds, &known, &mut partition_fuel)
                    {
                        steps.push(Step::Partition { partition });
                        for w in wires {
                            known.wires.insert(w);
                            pending.remove(&w);
                            work.notify(signal_for(w));
                        }
                        continue;
                    }
                }
                if !tower_attempted {
                    tower_attempted = true;
                    if let Ok(rows) = super::tower::find(c, index, &known.wires)
                        && let Ok(facts) = super::tower::check(c, &known.wires, &rows)
                    {
                        steps.push(Step::QuadraticTower {
                            quadratic_tower: rows,
                        });
                        for w in facts.wires {
                            known.wires.insert(w);
                            pending.remove(&w);
                            work.notify(signal_for(w));
                        }
                        continue;
                    }
                }
                break;
            }
            // Prefer a short prefix when the final outputs are already isolated.
            found.sort_by_key(|(w, _)| !pending.contains(w));
            for (w, step) in found {
                steps.push(step);
                known.wires.insert(w);
                work.notify(signal_for(w));
                pending.remove(&w);
                if pending.is_empty() {
                    break;
                }
            }
            continue;
        };
        // An indicator can determine z first. A subsequent pivot on the same
        // equation can then establish h if the zero branch is impossible.
        let special = if used[id] {
            None
        } else if use_pivots && let Some(wake) = ctx.indicators().apply(id, &mut known) {
            Some((Step::Indicator { indicator: id }, wake))
        } else {
            ctx.special(id, &mut known, None)
                .map(|wake| (Step::Block(vec![id]), wake))
        };
        if let Some((step, wake)) = special {
            steps.push(step);
            used[id] = true;
            if wake.is_empty() {
                for consumer in ctx.memory.consumers(id) {
                    work.enqueue(consumer);
                }
            }
            for w in wake {
                if known.wires.contains(&w) {
                    pending.remove(&w);
                }
                work.notify(signal_for(w));
            }
            continue;
        }
        if use_pivots
            && let Some(w) = ctx
                .pivots
                .prove(c, &ctx.bounds, id, &known, &mut pivot_fuel, false)
        {
            steps.push(Step::Pivot { pivot: id });
            used[id] = true;
            known.wires.insert(w);
            work.notify(signal_for(w));
            pending.remove(&w);
            continue;
        }
        if use_packing
            && let Some(w) = ctx
                .pivots
                .prove(c, &ctx.bounds, id, &known, &mut gap_fuel, true)
        {
            steps.push(Step::Gap { gap: id });
            used[id] = true;
            known.wires.insert(w);
            work.notify(signal_for(w));
            pending.remove(&w);
            continue;
        }
        if used[id] {
            continue;
        }
        if use_packing
            && let Some(wires) = ctx
                .pivots
                .canonical(c, &ctx.bounds, id, &known, &mut prefix_fuel)
        {
            advance = forward_fuel > 0;
            steps.push(Step::Canonical { canonical: id });
            used[id] = true;
            for w in wires {
                known.wires.insert(w);
                work.notify(signal_for(w));
                pending.remove(&w);
            }
            continue;
        }
        let Some(row) = residual(c, id, &known) else {
            continue;
        };
        match row.as_slice() {
            [(_, _)] => steps.push(Step::Block(vec![id])),
            &[a, b] if ctx.bounds.proves(a, b) => steps.push(Step::Division { division: id }),
            &[(x, a), (y, b)] => {
                let (other, u, v) = *pairs.entry((x, y)).or_insert_with(|| {
                    tree_dirty = true;
                    (id, a, b)
                });
                if a * v == b * u {
                    continue;
                }
                used[other] = true;
                steps.push(Step::Block(vec![other, id]));
            }
            _ => continue,
        }
        used[id] = true;
        for (w, _) in row {
            known.wires.insert(w);
            pending.remove(&w);
            work.notify(signal_for(w));
        }
    }
    steps
}

/// Check every premise in order. Cache only an invertibility fact about a
/// concrete ordered coefficient matrix, never a result about any witness.
fn replay(
    ctx: &Context<'_>,
    mut known: Known,
    steps: &[Step],
    trace: Option<&Trace>,
) -> Result<(BTreeMap<Witness, usize>, usize)> {
    let c = ctx.c;
    let mut cuts: BTreeMap<_, _> = ctx
        .goals
        .intersection(&known.wires)
        .map(|w| (*w, 0))
        .collect();
    let mut used = BTreeSet::new();
    let mut matrices = HashSet::new();
    let mut sparse_fuel = RankBudget::new(sparse::BUDGET);
    let mut pivot_fuel = pivot::BUDGET;
    let mut gap_fuel = pivot::BUDGET;
    let mut partition_fuel = partition::BUDGET;
    let mut prefix_fuel = pivot::PREFIX_BUDGET;
    let mut forward_fuel = sweep_budget(c);
    let mut reused = 0;
    let mut tower_used = false;
    for (i, step) in steps.iter().enumerate() {
        let mut record = |w| {
            if ctx.goals.contains(&w) {
                cuts.entry(w).or_insert(i + 1);
            }
        };
        let block = match step {
            Step::Block(block) => block,
            Step::QuadraticTower { quadratic_tower } => {
                ensure!(!tower_used, "repeated quadratic tower");
                tower_used = true;
                let facts = super::tower::check(c, &known.wires, quadratic_tower)?;
                if let Some(t) = trace {
                    t.log(
                        4,
                        "quadratic-tower",
                        format_args!(
                            "{} rows, {} formal roots, {} nodes => {} equal wires",
                            quadratic_tower.len(),
                            facts.roots,
                            facts.nodes,
                            facts.wires.len()
                        ),
                    );
                }
                for w in facts.wires {
                    known.wires.insert(w);
                    record(w);
                }
                continue;
            }
            Step::SparseRank { sparse_rank } => {
                for w in sparse::check(c, &known, sparse_rank, &mut sparse_fuel, trace)? {
                    known.wires.insert(w);
                    record(w);
                }
                continue;
            }
            Step::AffineTree { affine_tree } => {
                for w in tree::check(c, &known, affine_tree, &mut used, trace)? {
                    known.wires.insert(w);
                    record(w);
                }
                continue;
            }
            Step::Partition { partition } => {
                let wires =
                    partition::check(c, &ctx.bounds, &known, partition, &mut partition_fuel)
                        .ok_or_else(|| eyre!("invalid partition or budget exceeded"))?;
                if let Some(t) = trace {
                    t.log(
                        4,
                        "partition",
                        format_args!(
                            "selectors {partition:?}, {} cases => {} equal wires",
                            1usize << partition.len(),
                            wires.len()
                        ),
                    );
                }
                for w in wires {
                    known.wires.insert(w);
                    record(w);
                }
                continue;
            }
            Step::Forward { forward: count } => {
                ensure!(forward_fuel > 0, "forward sweep budget exceeded");
                forward_fuel -= 1;
                let wires = forward(c, &mut known);
                ensure!(
                    !wires.is_empty() && wires.len() == *count,
                    "invalid forward sweep"
                );
                if let Some(t) = trace {
                    t.log(
                        4,
                        "forward",
                        format_args!("ordered ACIR sweep => {count} equal wires"),
                    );
                }
                for w in wires {
                    record(w);
                }
                continue;
            }
            Step::Digits { digits } => {
                for w in combination::digits::check(c, &known, &ctx.bounds, digits, trace)? {
                    known.wires.insert(w);
                    record(w);
                }
                continue;
            }
            Step::Canonical { canonical: id } => {
                ensure!(used.insert(*id), "repeated canonical row");
                let wires = ctx
                    .pivots
                    .canonical(c, &ctx.bounds, *id, &known, &mut prefix_fuel)
                    .ok_or_else(|| eyre!("unproved canonical representation"))?;
                if let Some(t) = trace {
                    t.log(
                        4,
                        "canonical",
                        format_args!(
                            "E{id} proved < p by prefix exclusion => {} equal digits",
                            wires.len()
                        ),
                    );
                }
                for w in wires {
                    known.wires.insert(w);
                    record(w);
                }
                continue;
            }
            Step::Pivot { pivot: id } | Step::Gap { gap: id } => {
                let gaps = matches!(step, Step::Gap { .. });
                let budget = if gaps { &mut gap_fuel } else { &mut pivot_fuel };
                let w = ctx
                    .pivots
                    .prove(c, &ctx.bounds, *id, &known, budget, gaps)
                    .ok_or_else(|| eyre!("unproved nonzero pivot"))?;
                if let Some(t) = trace {
                    math::equation(t, c, *id);
                    t.log(
                        4,
                        if gaps { "gap" } else { "pivot" },
                        format_args!("E{id} zero coefficient excluded => Δw{} = 0", w.0),
                    );
                }
                known.wires.insert(w);
                record(w);
                continue;
            }
            Step::Indicator { indicator: id } => {
                ensure!(used.insert(*id), "repeated local opcode");
                let wake = ctx
                    .indicators()
                    .apply(*id, &mut known)
                    .ok_or_else(|| eyre!("unproved affine zero test"))?;
                if let Some(t) = trace {
                    math::equation(t, c, *id);
                    t.log(
                        4,
                        "indicator",
                        format_args!("E{id} affine zero test => equal {wake:?}"),
                    );
                }
                for w in wake {
                    record(w);
                }
                continue;
            }
            Step::Division { division: id } => {
                ensure!(used.insert(*id), "repeated local opcode");
                let row = residual(c, *id, &known).ok_or_else(|| eyre!("invalid division row"))?;
                let &[a, b] = row.as_slice() else {
                    bail!("invalid division width")
                };
                ensure!(ctx.bounds.proves(a, b), "unproved division bounds");
                if let Some(t) = trace {
                    math::equation(t, c, *id);
                    t.log(
                        4,
                        "division",
                        format_args!("E{id} integer bounds => Δw{} = Δw{} = 0", a.0.0, b.0.0),
                    );
                }
                for (w, _) in row {
                    known.wires.insert(w);
                    record(w);
                }
                continue;
            }
            Step::Joint { joint } => {
                let calls = ctx
                    .calls
                    .as_ref()
                    .ok_or_else(|| eyre!("no joint call sites"))?;
                let w = calls.check(&mut known, joint, trace)?;
                known.wires.insert(w);
                record(w);
                continue;
            }
            Step::Combination { combination } => {
                let w = combination::check(c, &known, combination, trace)?;
                known.wires.insert(w);
                record(w);
                continue;
            }
        };
        ensure!(matches!(block.len(), 1 | 2), "invalid local block size");
        if let [id] = block.as_slice()
            && let Some(wake) = ctx.special(*id, &mut known, trace)
        {
            ensure!(used.insert(*id), "repeated local opcode");
            for w in wake {
                if known.wires.contains(&w) {
                    record(w);
                }
            }
            continue;
        }
        let mut rows = Vec::new();
        for &id in block {
            ensure!(used.insert(id), "repeated local opcode");
            let row =
                residual(c, id, &known).ok_or_else(|| eyre!("invalid local block dependency"))?;
            ensure!(row.len() == block.len(), "invalid local block width");
            rows.push(row);
        }
        // A singleton has a nonzero coefficient by construction. A pair
        // needs the same two columns and a nonsingular constant matrix.
        if let [first, second] = rows.as_slice() {
            ensure!(
                first[0].0 == second[0].0 && first[1].0 == second[1].0,
                "invalid local block columns"
            );
            let matrix = [first[0].1, first[1].1, second[0].1, second[1].1];
            if matrices.insert(matrix) {
                let [a, b, c, d] = matrix;
                ensure!(!(a * d - b * c).is_zero(), "singular local block");
            } else {
                reused += 1;
            }
        }
        if let Some(t) = trace {
            math::rank(t, c, block, &rows);
        }
        for &(w, _) in &rows[0] {
            known.wires.insert(w);
            record(w);
        }
    }
    Ok((cuts, reused))
}
