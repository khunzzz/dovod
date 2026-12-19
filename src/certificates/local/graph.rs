//! One checked prefix chain per ACIR definition, scoped to one program.
//! An edge imports a uniqueness implication, never another call's value.
use super::*;
use acir::circuit::Program;
use std::collections::VecDeque;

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
}

impl Graph {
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
        c: &Circuit<F>,
        fixed: CliFixedMode,
        supplied: Option<Steps>,
        trace: Option<&Trace>,
    ) -> Result<()> {
        ensure!(!self.nodes.contains_key(&id), "duplicate local definition");
        ensure!(
            c.public_parameters.0.is_disjoint(&c.private_parameters),
            "overlapping parameter sets"
        );
        ensure!(c.opcodes.len() <= 300_000, "too many local opcodes");
        let mut mixed = false;
        let mut calls = false;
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
                Opcode::AssertZero(e) => ensure!(
                    e.mul_terms.len() + e.linear_combinations.len() <= 64,
                    "local row too wide"
                ),
                Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE { .. })
                | Opcode::BrilligCall { .. } => mixed = true,
                Opcode::Call { .. } => calls = true,
                _ => bail!("unsupported local opcode"),
            }
        }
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
        let index = OpcodeIndex::new(c);
        let ctx = Context {
            c,
            facts: mixed.then(|| Facts::new(c, &index)),
            graph: self,
            nonzero,
        };
        let verifying = supplied.is_some();
        let mut steps = supplied.unwrap_or_else(|| schedule(&ctx, known.clone(), &index));
        let (cuts, reused) = replay(&ctx, known, &steps, trace)?;
        let end = cuts
            .values()
            .copied()
            .max()
            .ok_or_else(|| eyre!("no local certificate: target not established"))?;
        ensure!(!verifying || end == steps.len(), "extra local step");
        steps.truncate(end);
        let mut seen = BTreeSet::new();
        let mut children = vec![];
        for (i, step) in steps.iter().enumerate() {
            if let [op] = step.as_slice()
                && let Opcode::Call { id, .. } = &c.opcodes[*op]
                && seen.insert(id.as_usize())
            {
                children.push((i + 1, id.as_usize()));
            }
        }
        let schema = if calls {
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
                steps,
                cuts,
                inputs,
                lanes,
                children,
                schema,
                reused,
                position: self.nodes.len(),
            },
        );
        Ok(())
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
    ) -> Vec<(usize, &[Vec<usize>])> {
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
    ) -> Result<LocalProof<&'a [Vec<usize>]>> {
        let node = self
            .nodes
            .get(&claim.circuit)
            .ok_or_else(|| eyre!("no local certificate"))?;
        let &end = node
            .cuts
            .get(&Witness(claim.witness))
            .ok_or_else(|| eyre!("target not established: no local certificate"))?;
        let proof = LocalProof {
            schema: node.schema.into(),
            artifact_sha256: digest.into(),
            program: claim.program,
            circuit: claim.circuit,
            fixed: claim.fixed.as_str().into(),
            witness: claim.witness,
            dependencies: self.dependencies(claim.circuit, end, trace),
            steps: &node.steps[..end],
        };
        // Each row id has at most six digits; avoid encoding a large human
        // report just to check the size of each standalone prefix.
        let bound = 512
            + 16 * end
            + proof
                .dependencies
                .iter()
                .map(|(_, s)| 32 + 16 * s.len())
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

pub(in crate::certificates) fn run(
    claim: &Claim,
    certificate: Option<&Path>,
    from_prove: bool,
) -> Result<String> {
    let bytes = read(&claim.artifact, 8 * MAX_BYTES, false)?;
    let p = decode_bounded(&bytes, claim.program, 48 * MAX_BYTES as u64)?;
    let digest = format!(
        "{:064x}",
        num_bigint::BigUint::from_bytes_be(&Sha256::digest(&bytes))
    );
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
            if from_prove {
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
        } else {
            serde_json::from_slice(&raw)?
        };
        ensure!(
            from_prove || raw.len() <= limit(&s.schema),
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
        for (i, steps) in s.dependencies {
            ensure!(i != root && i != 0, "invalid local dependency");
            let fun = p
                .functions
                .get(i)
                .ok_or_else(|| eyre!("invalid local dependency"))?;
            graph.build(i, fun, CliFixedMode::AllParams, Some(steps), None)?;
        }
        let len = s.steps.len();
        graph.build(root, c, claim.fixed, Some(s.steps), None)?;
        let checked = graph.proof(claim, &digest, None)?;
        ensure!(
            checked.schema == s.schema
                && checked.steps.len() == len
                && checked.dependencies.len() == n,
            "local statement mismatch or extra local step"
        );
        return Ok(serde_json::json!({"status":"verified","schema":s.schema,"artifact_sha256":digest,"program":claim.program,"circuit":root,"fixed":s.fixed,"witness":s.witness,"steps":len,"reused":graph.nodes[&root].reused}).to_string());
    }
    for i in order(&p) {
        if i == root {
            break;
        }
        let _ = graph.build(i, &p.functions[i], CliFixedMode::AllParams, None, None);
    }
    graph.build(root, c, claim.fixed, None, None)?;
    Ok(serde_json::to_string(&graph.proof(claim, &digest, None)?)?)
}
