//! Small composable uniqueness proofs. The untrusted schedule names only
//! ACIR rows. Replay reconstructs both the variables and the coefficients.
use super::{
    auto::Trace,
    command::{Claim, read},
    math,
    statement::decode_bounded,
};
use crate::{
    cli::CliFixedMode,
    translate::{
        OpcodeIndex, Worklist,
        guarded::{Facts, pair},
        signal_for,
    },
    weighted::MAX_BYTES,
};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode, opcodes::BlackBoxFuncCall},
    native_types::Witness,
};
use color_eyre::eyre::{Result, bail, ensure, eyre};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    collections::{BTreeMap, BTreeSet, HashSet},
    path::Path,
};

mod graph;
mod shared;
pub(super) use graph::{Graph, order, run};
pub(super) use shared::{LocalRef, Report};

type Steps = Vec<Vec<usize>>;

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
    c: &'a Circuit<F>,
    facts: Option<Facts>,
    graph: &'a Graph,
    nonzero: BTreeMap<Witness, usize>,
}

impl Context<'_> {
    fn special(&self, id: usize, known: &mut Known, trace: Option<&Trace>) -> Option<Vec<Witness>> {
        match self.c.opcodes.get(id)? {
            Opcode::Call { .. } => self.graph.apply(&self.c.opcodes[id], id, known, trace),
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

fn schedule(ctx: &Context<'_>, mut known: Known, index: &OpcodeIndex) -> Steps {
    let c = ctx.c;
    let mut pending: BTreeSet<_> = c
        .return_values
        .0
        .difference(&known.wires)
        .copied()
        .collect();
    let mut work = Worklist::new(index, c.opcodes.len());
    let mut used = vec![false; c.opcodes.len()];
    let mut pairs = BTreeMap::new();
    let mut steps = Vec::new();
    while !pending.is_empty() {
        let Some(id) = work.pop() else { break };
        if used[id] {
            continue;
        }
        if let Some(wake) = ctx.special(id, &mut known, None) {
            steps.push(vec![id]);
            used[id] = true;
            for w in wake {
                if known.wires.contains(&w) {
                    pending.remove(&w);
                }
                work.notify(signal_for(w));
            }
            continue;
        }
        let Some(row) = residual(c, id, &known) else {
            continue;
        };
        match row.as_slice() {
            [(_, _)] => steps.push(vec![id]),
            &[(x, a), (y, b)] => {
                let (other, u, v) = *pairs.entry((x, y)).or_insert((id, a, b));
                if a * v == b * u {
                    continue;
                }
                used[other] = true;
                steps.push(vec![other, id]);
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
    steps: &[Vec<usize>],
    trace: Option<&Trace>,
) -> Result<(BTreeMap<Witness, usize>, usize)> {
    let c = ctx.c;
    let mut cuts: BTreeMap<_, _> = c
        .return_values
        .0
        .intersection(&known.wires)
        .map(|w| (*w, 0))
        .collect();
    let mut used = BTreeSet::new();
    let mut matrices = HashSet::new();
    let mut reused = 0;
    for (i, block) in steps.iter().enumerate() {
        let mut record = |w| {
            if c.return_values.0.contains(&w) {
                cuts.entry(w).or_insert(i + 1);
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
