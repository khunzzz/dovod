//! One checked prefix chain per ACIR definition, scoped to one program.
//! An edge imports a uniqueness implication, never another call's value.
use super::*;
use acir::circuit::Program;
use std::collections::VecDeque;

mod reference;
pub(in crate::certificates) use reference::{ReferenceArgs, run as reference};
mod strong;
pub(crate) use strong::FunctionProofs;
pub(in crate::certificates) use strong::run as function_proof;

enum Scope<'a> {
    Returns(CliFixedMode),
    Strong(&'a BTreeSet<Witness>),
    Coverage(&'a BTreeSet<Witness>),
}

// An opaque, stateless relation can only restrict the set of solutions.
// Keep all wires in scope. Only an explicit Functional step may use it.
pub(super) fn omitted_box(op: &Opcode<F>) -> bool {
    matches!(op, Opcode::BlackBoxFuncCall(b) if !matches!(b,
        BlackBoxFuncCall::RANGE { .. } | BlackBoxFuncCall::AND { .. } | BlackBoxFuncCall::XOR { .. }))
}

const V10: &str = "dovod-local-bn254-v10";
const V11: &str = "dovod-local-bn254-v11";
const V13: &str = "dovod-local-bn254-v13";
const V12: &str = "dovod-local-bn254-v12";
const V9: &str = "dovod-local-bn254-v9";
const V8: &str = "dovod-local-bn254-v8";
const V7: &str = "dovod-local-bn254-v7";
const V6: &str = "dovod-local-bn254-v6";
const V5: &str = "dovod-local-bn254-v5";
const V4: &str = "dovod-local-bn254-v4";

pub(in crate::certificates) fn order(p: &Program<F>) -> Vec<usize> {
    let n = p.functions.len();
    let mut callers = vec![vec![]; n];
    let mut counts = vec![0usize; n];
    for (i, c) in p.functions.iter().enumerate() {
        for op in &c.opcodes {
            if let Opcode::Call { id, .. } = op
                && let Some(list) = callers.get_mut(id.as_usize())
            {
                list.push(i);
                counts[i] += 1;
            }
        }
    }
    let mut queue: VecDeque<_> = (0..n).filter(|&i| counts[i] == 0).collect();
    let mut result = Vec::new();
    while let Some(i) = queue.pop_front() {
        result.push(i);
        for &j in &callers[i] {
            counts[j] -= 1;
            if counts[j] == 0 {
                queue.push_back(j);
            }
        }
    }
    // No circular assumptions: only earlier, fully replayed nodes are visible.
    result.extend((0..n).filter(|&i| counts[i] != 0));
    result
}

struct Node {
    steps: Steps,
    cuts: BTreeMap<Witness, usize>,
    inputs: Option<usize>,
    lanes: Vec<Witness>,
    children: Vec<(usize, usize)>, // first use (one-based), function ID
    schema: &'static str,
    first_extended: Option<usize>,
    first_tree: Option<usize>,
    first_sparse: Option<usize>,
    first_v7: Option<usize>,
    first_v9: Option<usize>,
    first_v10: Option<usize>,
    first_v11: Option<usize>,
    first_v12: Option<usize>,
    first_v13: Option<usize>,
    first_v8: Option<usize>,
    extra_bytes: usize,
    reused: usize,
    position: usize,
}

// A graph belongs to one program. Nodes are immutable after insertion and
// children point only to earlier definitions. Cache IDs, never verdicts or values.
struct LastClosure {
    root: usize,
    direct: usize,
    ids: Vec<usize>,
}
#[derive(Default)]
pub(in crate::certificates) struct Graph {
    nodes: BTreeMap<usize, Node>,
    last: std::cell::RefCell<Option<LastClosure>>,
    large: bool,
}

impl Graph {
    fn prepare_dependencies(&mut self, p: &Program<F>, root: usize) {
        for i in order(p) {
            if i == root {
                break;
            }
            let _ = self.build(i, p, CliFixedMode::AllParams, None, None);
        }
    }

    fn import_dependencies(
        &mut self,
        p: &Program<F>,
        root: usize,
        dependencies: Vec<(usize, Steps)>,
    ) -> Result<()> {
        for (i, steps) in dependencies {
            ensure!(i != root && i != 0, "invalid local dependency");
            self.build(i, p, CliFixedMode::AllParams, Some(steps), None)?;
        }
        Ok(())
    }

    pub(super) fn apply(
        &self,
        op: &Opcode<F>,
        site: usize,
        known: &mut Known,
        trace: Option<&Trace>,
    ) -> Option<Vec<Witness>> {
        let Opcode::Call {
            id,
            inputs,
            outputs,
            predicate,
        } = op
        else {
            return None;
        };
        let callee = id.as_usize();
        let node = self.nodes.get(&callee)?;
        let has = |w| known.wires.contains(w);
        // ACVM binds input i to wi, returns in PublicInputs order and zeroes
        // inactive calls. Both executions must agree on the predicate too.
        if callee == 0
            || node.inputs != Some(inputs.len())
            || node.lanes.len() != outputs.len()
            || !inputs.iter().all(has)
            || !predicate.linear_combinations.iter().all(|(_, w)| has(w))
            || !predicate.mul_terms.iter().all(|(_, x, y)| has(x) && has(y))
        {
            return None;
        }
        let mut wake = vec![];
        for (lane, &w) in node.lanes.iter().zip(outputs) {
            if node.cuts.contains_key(lane) && known.wires.insert(w) {
                wake.push(w);
                if let Some(t) = trace {
                    t.log(
                        4,
                        "call",
                        format_args!(
                            "E{site} c{callee}/w{} equal args {:?} and predicate => Δw{} = 0",
                            lane.0, inputs, w.0
                        ),
                    );
                }
            }
        }
        (!wake.is_empty()).then_some(wake)
    }

    pub(in crate::certificates) fn build(
        &mut self,
        id: usize,
        program: &Program<F>,
        fixed: CliFixedMode,
        supplied: Option<Steps>,
        trace: Option<&Trace>,
    ) -> Result<()> {
        self.build_for(id, program, Scope::Returns(fixed), supplied, trace)
    }

    fn build_for(
        &mut self,
        id: usize,
        program: &Program<F>,
        scope: Scope<'_>,
        supplied: Option<Steps>,
        trace: Option<&Trace>,
    ) -> Result<()> {
        let c = program
            .functions
            .get(id)
            .ok_or_else(|| eyre!("invalid local definition"))?;
        ensure!(!self.nodes.contains_key(&id), "duplicate local definition");
        ensure!(
            c.public_parameters.0.is_disjoint(&c.private_parameters),
            "overlapping parameter sets"
        );
        let op_limit = if self.large { 600_000 } else { 300_000 };
        ensure!(c.opcodes.len() <= op_limit, "too many local opcodes");
        let mut mixed = false;
        let mut wide_terms = 0usize;
        let mut widest = 0;
        let mut calls = false;
        let mut bitwise = false;
        let mut has_memory = false;
        let mut nonzero = BTreeMap::new();
        for (site, op) in c.opcodes.iter().enumerate() {
            if let Opcode::AssertZero(e) = op
                && !e.q_c.is_zero()
                && e.linear_combinations.is_empty()
                && let &[(k, a, b)] = e.mul_terms.as_slice()
                && !k.is_zero()
            {
                nonzero.insert(a, site);
                nonzero.insert(b, site);
            }
            match op {
                Opcode::AssertZero(e) => {
                    if !local_width(e) {
                        let width = e.mul_terms.len() + e.linear_combinations.len();
                        widest = widest.max(width);
                        wide_terms += width;
                    }
                }
                Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE { .. })
                | Opcode::BrilligCall { .. } => mixed = true,
                Opcode::MemoryInit { .. } | Opcode::MemoryOp { .. } => has_memory = true,
                Opcode::Call { .. } => calls = true,
                Opcode::BlackBoxFuncCall(
                    BlackBoxFuncCall::AND { .. } | BlackBoxFuncCall::XOR { .. },
                ) => bitwise = true,
                _ if !matches!(scope, Scope::Returns(_)) && omitted_box(op) => {}
                _ => bail!("unsupported local opcode"),
            }
        }
        // Preserve the existing tower path, including replay of old certificates.
        // In the enlarged function profile admit a bounded number of extra
        // products. All rules still see the entire original row, in both passes.
        let monic_only = wide_terms > 0 && implicit::wide_arithmetic(c);
        if monic_only {
            // No range or guard rules run in this mode.
            mixed = false;
        } else if wide_terms > 0 {
            ensure!(
                self.large
                    && !matches!(scope, Scope::Returns(_))
                    && widest <= 128
                    && wide_terms <= 8192,
                "local row too wide (maximum {widest} terms, {wide_terms} total in wide rows)"
            );
        }
        let (fixed, goals) = match scope {
            Scope::Returns(fixed) => (fixed, &c.return_values.0),
            Scope::Strong(goals) | Scope::Coverage(goals) => (CliFixedMode::AllParams, goals),
        };
        let args = c.circuit_arguments();
        let inputs = args
            .iter()
            .enumerate()
            .all(|(i, w)| w.0 as usize == i)
            .then_some(args.len());
        let known = Known {
            wires: match fixed {
                CliFixedMode::Public => c.public_parameters.0.clone(),
                CliFixedMode::AllParams => args,
            },
            ..Default::default()
        };
        let mut index = OpcodeIndex::new(c);
        let ctx = Context {
            goals,
            c,
            memory: if has_memory {
                memory::Plan::build(c, &mut index)?
            } else {
                memory::Plan::default()
            },
            facts: mixed.then(|| Facts::new(c, &index)),
            pivots: pivot::Plan::new(&index, nonzero),
            indicators: std::cell::OnceCell::new(),
            defer_pivots: matches!(scope, Scope::Returns(_)),
            bounds: if mixed || bitwise {
                division::Bounds::new(c)
            } else {
                division::Bounds::default()
            },
            graph: self,
            calls: calls.then(|| joint::Calls::new(program, id, fixed)),
        };
        let verifying = supplied.is_some();
        let mut steps = match supplied {
            Some(steps) => {
                ensure!(
                    !monic_only || matches!(steps.as_slice(), [Step::MonicTower { .. }]),
                    "wide rows require a single monic tower"
                );
                steps
            }
            None if monic_only => vec![Step::MonicTower {
                monic_tower: implicit::find(c, &index, &known.wires)?,
            }],
            None => schedule(&ctx, known.clone(), &index),
        };
        let (cuts, reused) = replay(&ctx, &index, known, &steps, trace)?;
        if matches!(scope, Scope::Strong(_)) {
            // Only replay records a cut. In particular a product proved
            // equal by a guard does not establish either factor separately.
            ensure!(
                !goals.is_empty() && cuts.keys().eq(goals.iter()),
                "no strong certificate: established {} of {} targets",
                cuts.len(),
                goals.len()
            );
        }
        let end = cuts
            .values()
            .copied()
            .max()
            .ok_or_else(|| eyre!("no local certificate: target not established"))?;
        ensure!(!verifying || end == steps.len(), "extra local step");
        steps.truncate(end);
        let mut seen = BTreeSet::new();
        let mut children = vec![];
        let mut first_extended = None;
        let mut first_tree = None;
        let mut first_sparse = None;
        let mut first_v7 = None;
        let mut extra_bytes = 0;
        for (i, step) in steps.iter().enumerate() {
            if !matches!(step, Step::Block(_)) {
                first_extended.get_or_insert(i);
                extra_bytes += 24;
            }
            if matches!(step, Step::Pivot { .. } | Step::Indicator { .. }) {
                first_v7.get_or_insert(i);
            }
            if let Step::Partition { partition } = step {
                extra_bytes += 11 * partition.len();
            }
            if let Step::MonicTower { monic_tower } = step {
                for block in monic_tower {
                    extra_bytes += 100 + 7 * block.len();
                }
            }
            if let Step::QuadraticTower { quadratic_tower } = step {
                extra_bytes += 7 * quadratic_tower.len();
            }
            if let Step::SparseRank { sparse_rank } = step {
                first_sparse.get_or_insert(i);
                extra_bytes += 16 * sparse_rank.len();
            }
            if let Step::AffineTree { affine_tree } = step {
                first_tree.get_or_insert(i);
                extra_bytes += 7 * affine_tree.len();
            }
            if let Step::Joint { joint } = step {
                // A path contains at most 17 six-digit opcode IDs.
                extra_bytes += 216 * joint.len();
            }
            if let Step::Combination { combination }
            | Step::Digits {
                digits: combination,
            } = step
            {
                // 6 digits for the row, 77 for a canonical scalar, punctuation.
                extra_bytes += 96 * combination.len();
            }
            if let Step::Block(block) = step
                && let [op] = block.as_slice()
                && let Opcode::Call { id, .. } = &c.opcodes[*op]
                && seen.insert(id.as_usize())
            {
                children.push((i + 1, id.as_usize()));
            }
        }
        let schema = if bitwise || has_memory {
            V4
        } else if calls {
            "dovod-local-bn254-v3"
        } else if mixed {
            "dovod-local-bn254-v2"
        } else {
            "dovod-local-bn254-v1"
        };
        let lanes = c.return_values.0.iter().copied().collect();
        self.nodes.insert(
            id,
            Node {
                first_v9: steps.iter().position(Step::needs_v9),
                first_v10: steps.iter().position(Step::needs_v10),
                first_v11: steps.iter().position(Step::needs_v11),
                first_v13: steps.iter().position(Step::needs_v13),
                first_v12: steps.iter().position(Step::needs_v12),
                first_v8: steps.iter().position(Step::needs_v8),
                steps,
                cuts,
                inputs,
                lanes,
                children,
                schema,
                first_extended,
                first_tree,
                first_sparse,
                first_v7,
                extra_bytes,
                reused,
                position: self.nodes.len(),
            },
        );
        Ok(())
    }

    // Only the most recently inserted root can be detached. Earlier nodes
    // have no edges to it, and its cached closure must not survive reuse.
    pub(super) fn take_root(&mut self, id: usize) -> Steps {
        self.last.take();
        let node = self.nodes.remove(&id).expect("just built");
        debug_assert_eq!(node.position, self.nodes.len());
        node.steps
    }

    pub(in crate::certificates) fn into_nodes(self, program: usize) -> Vec<(usize, usize, Steps)> {
        let mut nodes: Vec<_> = self.nodes.into_iter().collect();
        nodes.sort_by_key(|(_, node)| node.position);
        nodes
            .into_iter()
            .map(|(i, node)| (program, i, node.steps))
            .collect()
    }

    fn dependencies(
        &self,
        root: usize,
        end: usize,
        trace: Option<&Trace>,
    ) -> Vec<(usize, &[Step])> {
        // Ordered by first use, so equal cut counts imply identical direct
        // children. All transitive children use their full checked rows.
        let direct = self.nodes[&root]
            .children
            .partition_point(|&(first, _)| first <= end);
        if direct == 0 {
            return vec![];
        }
        if let Some(last) = &*self.last.borrow()
            && (last.root, last.direct) == (root, direct)
        {
            if let Some(t) = trace {
                t.log(
                    3,
                    "deps",
                    format_args!("reuse c{root} direct={direct} total={}", last.ids.len()),
                );
            }
            return last
                .ids
                .iter()
                .map(|&id| (id, self.nodes[&id].steps.as_slice()))
                .collect();
        }
        let mut visited = BTreeSet::new();
        let mut stack = vec![(root, end)];
        let mut deps = vec![];
        while let Some((i, len)) = stack.pop() {
            for &(first, child) in &self.nodes[&i].children {
                if first > len {
                    break;
                }
                if visited.insert(child) {
                    let rows = self.nodes[&child].steps.as_slice();
                    stack.push((child, rows.len()));
                    deps.push((child, rows));
                }
            }
        }
        deps.sort_by_key(|(i, _)| self.nodes[i].position);
        *self.last.borrow_mut() = Some(LastClosure {
            root,
            direct,
            ids: deps.iter().map(|(id, _)| *id).collect(),
        });
        deps
    }

    pub(in crate::certificates) fn proof<'a>(
        &'a self,
        claim: &Claim,
        digest: &str,
        trace: Option<&Trace>,
    ) -> Result<LocalProof<&'a [Step]>> {
        let node = self
            .nodes
            .get(&claim.circuit)
            .ok_or_else(|| eyre!("no local certificate"))?;
        let &end = node
            .cuts
            .get(&Witness(claim.witness))
            .ok_or_else(|| eyre!("target not established: no local certificate"))?;
        let dependencies = self.dependencies(claim.circuit, end, trace);
        let extended = node.first_extended.is_some_and(|i| i < end)
            || dependencies.iter().any(|(id, _)| {
                self.nodes[id].schema == V4 || self.nodes[id].first_extended.is_some()
            });
        let tree = node.first_tree.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_tree.is_some());
        let sparse = node.first_sparse.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_sparse.is_some());
        let v13 = node.first_v13.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_v13.is_some());
        let v12 = node.first_v12.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_v12.is_some());
        let v11 = node.first_v11.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_v11.is_some());
        let v10 = node.first_v10.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_v10.is_some());
        let v9 = node.first_v9.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_v9.is_some());
        let v8 = node.first_v8.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_v8.is_some());
        let v7 = node.first_v7.is_some_and(|i| i < end)
            || dependencies
                .iter()
                .any(|(id, _)| self.nodes[id].first_v7.is_some());
        let proof = LocalProof {
            schema: if v13 {
                V13
            } else if v12 {
                V12
            } else if v11 {
                V11
            } else if v10 {
                V10
            } else if v9 {
                V9
            } else if v8 {
                V8
            } else if v7 {
                V7
            } else if sparse {
                V6
            } else if tree {
                V5
            } else if extended {
                V4
            } else {
                node.schema
            }
            .into(),
            artifact_sha256: digest.into(),
            program: claim.program,
            circuit: claim.circuit,
            fixed: claim.fixed.as_str().into(),
            witness: claim.witness,
            dependencies,
            steps: &node.steps[..end],
        };
        // Each row id has at most six digits; avoid encoding a large human
        // report just to check the size of each standalone prefix.
        let bound = 512
            + node.extra_bytes
            + 16 * end
            + proof
                .dependencies
                .iter()
                .map(|(id, s)| 32 + 16 * s.len() + self.nodes[id].extra_bytes)
                .sum::<usize>();
        let limit = limit(&proof.schema);
        ensure!(
            bound < limit || serde_json::to_vec(&proof)?.len() < limit,
            "local certificate exceeds output limit"
        );
        Ok(proof)
    }
}

fn limit(schema: &str) -> usize {
    if schema == "dovod-local-bn254-v1" {
        MAX_BYTES
    } else {
        4 * MAX_BYTES
    }
}

pub(in crate::certificates) fn load(
    artifact: &Path,
    program: usize,
) -> Result<(Program<F>, String)> {
    load_with_limits(artifact, program, false)
}

fn load_with_limits(artifact: &Path, program: usize, large: bool) -> Result<(Program<F>, String)> {
    let scale = if large { 2 } else { 1 };
    let bytes = read(artifact, scale * 8 * MAX_BYTES, false)?;
    let p = decode_bounded(&bytes, program, (scale * 48 * MAX_BYTES) as u64)?;
    let digest = format!(
        "{:064x}",
        num_bigint::BigUint::from_bytes_be(&Sha256::digest(&bytes))
    );
    Ok((p, digest))
}

pub(in crate::certificates) fn run(
    claim: &Claim,
    certificate: Option<&Path>,
    from_prove: bool,
    from_scan: bool,
) -> Result<String> {
    let (p, digest) = load(&claim.artifact, claim.program)?;
    let root = claim.circuit;
    let c = p
        .functions
        .get(root)
        .ok_or_else(|| eyre!("circuit index out of range"))?;
    ensure!(
        c.return_values.0.contains(&Witness(claim.witness)),
        "target must be an ACIR return witness"
    );
    let mut graph = Graph::default();
    if let Some(path) = certificate {
        let raw = read(
            path,
            if from_prove || from_scan {
                shared::LIMIT
            } else {
                4 * MAX_BYTES
            },
            true,
        )?;
        ensure!(
            raw.trim_ascii_start().starts_with(b"{"),
            "expected local proof object"
        );
        let s: LocalProof = if from_prove {
            shared::extract(&raw, claim)?
        } else if from_scan {
            scan::extract(&raw, claim)?
        } else {
            serde_json::from_slice(&raw)?
        };
        ensure!(
            from_prove || from_scan || raw.len() <= limit(&s.schema),
            "input exceeds local limit"
        );
        ensure!(
            s.artifact_sha256 == digest
                && s.program == claim.program
                && s.circuit == root
                && s.fixed == claim.fixed.as_str()
                && s.witness == claim.witness,
            "local statement mismatch"
        );
        let n = s.dependencies.len();
        graph.import_dependencies(&p, root, s.dependencies)?;
        let len = s.steps.len();
        graph.build(root, &p, claim.fixed, Some(s.steps), None)?;
        let checked = graph.proof(claim, &digest, None)?;
        ensure!(
            checked.schema == s.schema
                && checked.steps.len() == len
                && checked.dependencies.len() == n,
            "local statement mismatch or extra local step"
        );
        return Ok(serde_json::json!({"status":"verified","schema":s.schema,"artifact_sha256":digest,"program":claim.program,"circuit":root,"fixed":s.fixed,"witness":s.witness,"steps":len,"reused":graph.nodes[&root].reused}).to_string());
    }
    graph.prepare_dependencies(&p, root);
    graph.build(root, &p, claim.fixed, None, None)?;
    Ok(serde_json::to_string(&graph.proof(claim, &digest, None)?)?)
}
