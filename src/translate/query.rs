//! Construct target slices and local windows without separating an opcode's constraints.
use std::collections::{BTreeSet, HashMap};

use acir::native_types::Witness;

use super::{AcirModel, signal_for};
use crate::model::{Constraint, Query};

#[derive(Clone, Debug, Default)]
pub(super) struct WireIndex {
    edges_of: HashMap<usize, Vec<usize>>,
    groups_of: HashMap<usize, Vec<usize>>,
    omissions: std::sync::OnceLock<OmissionIndex>,
}

/// Index once per model: otherwise one omitted call makes even the already
/// determined targets of `--targets all` rescan the entire dependency graph.
#[derive(Clone, Debug, Default)]
struct OmissionIndex {
    component: HashMap<usize, usize>,
    local: HashMap<usize, Vec<usize>>,
    global: Vec<usize>,
}

impl OmissionIndex {
    fn build(model: &AcirModel, wires: &WireIndex) -> Self {
        let mut result = Self::default();
        let mut seen = vec![false; model.dependency_edges.len()];
        for (i, issue) in model.unsupported_issues.iter().enumerate() {
            if issue.wires.is_empty() {
                result.global.push(i);
                continue;
            }
            // push_unsupported_issue connects all non-fixed incident wires
            // in one hyperedge. Shared inputs are boundaries, not bridges.
            let Some(&seed) = issue
                .wires
                .iter()
                .find(|w| !model.input_indices.contains(w))
            else {
                continue;
            };
            let root = *result.component.entry(seed).or_insert(seed);
            result.local.entry(root).or_default().push(i);
            if root != seed {
                continue;
            }
            let mut todo = vec![seed];
            while let Some(wire) = todo.pop() {
                for &edge in wires.edges_of.get(&wire).into_iter().flatten() {
                    if std::mem::replace(&mut seen[edge], true) {
                        continue;
                    }
                    for &other in &model.dependency_edges[edge] {
                        if !model.input_indices.contains(&other)
                            && result.component.insert(other, root).is_none()
                        {
                            todo.push(other);
                        }
                    }
                }
            }
        }
        result
    }
}

/// One sliced per-target query plus whether the slice is already exact.
pub(crate) struct SlicedQuery {
    pub(crate) orig: Vec<Constraint>,
    pub(crate) alt: Vec<Constraint>,
    /// Exact relative to the translated constraints, not necessarily ACIR.
    /// Omitted opcodes still require independent validation of any SAT pair.
    pub(crate) is_exact: bool,
}

impl AcirModel {
    /// Materialize the common query without copying circuit-wide signal sets.
    pub(crate) fn query(&self, target: Witness, slice: SlicedQuery) -> Query<'_> {
        assert_eq!(
            self.report_memory_constraints, 0,
            "report-only memory has no solver query"
        );
        Query {
            n_wires: self.n_wires,
            inputs: &self.input_indices,
            known: &self.fixed_known_signals,
            target: signal_for(target),
            orig: slice.orig,
            alt: slice.alt,
        }
    }

    fn wire_index(&self) -> &WireIndex {
        self.wire_index.get_or_init(|| {
            let mut index = WireIndex::default();
            for (position, edge) in self.dependency_edges.iter().enumerate() {
                for wire in edge {
                    let list = index.edges_of.entry(*wire).or_default();
                    if list.last() != Some(&position) {
                        list.push(position);
                    }
                }
            }
            for (position, group) in self.constraint_groups.iter().enumerate() {
                for wire in &group.wires {
                    let list = index.groups_of.entry(*wire).or_default();
                    if list.last() != Some(&position) {
                        list.push(position);
                    }
                }
            }
            index
        })
    }

    pub(crate) fn is_fixed_known_signal(&self, signal: usize) -> bool {
        self.fixed_known_signals.contains(&signal)
    }

    /// Whether this target is decided without looking at any opcode: it is
    /// either a fixed input itself, or pinned by linear propagation from the
    /// fixed inputs. Such targets must not be reported `unsupported` just
    /// because something untranslated shares their component.
    pub(crate) fn is_trivially_determined(&self, target: Witness) -> bool {
        let signal = signal_for(target);
        self.input_indices.contains(&signal) || self.fixed_known_signals.contains(&signal)
    }

    pub(crate) fn unsupported_for_target(&self, target: Witness) -> Vec<&super::UnsupportedIssue> {
        if self.unsupported_issues.is_empty() || self.input_indices.contains(&signal_for(target)) {
            return Vec::new();
        }
        let wires = self.wire_index();
        let index = wires
            .omissions
            .get_or_init(|| OmissionIndex::build(self, wires));
        let mut ids = index.global.clone();
        if let Some(root) = index.component.get(&signal_for(target)) {
            ids.extend_from_slice(&index.local[root]);
            if !index.global.is_empty() {
                ids.sort_unstable();
            }
        }
        ids.into_iter()
            .map(|i| &self.unsupported_issues[i])
            .collect()
    }

    /// Fixed inputs are boundaries for report notes only, not for SMT.
    pub(crate) fn abstraction_groups(
        &self,
        targets: &[usize],
    ) -> (Vec<Vec<usize>>, Vec<Option<usize>>) {
        if self.abstracted_issues.is_empty() || targets.is_empty() {
            return (vec![], vec![None; targets.len()]);
        }
        let index = self.wire_index();
        let mut group_of = HashMap::new();
        let mut seen = vec![false; self.dependency_edges.len()];
        let mut groups = Vec::new();
        for &seed in targets {
            if self.input_indices.contains(&seed) || group_of.contains_key(&seed) {
                continue;
            }
            let group = groups.len();
            groups.push(Vec::new());
            group_of.insert(seed, group);
            let mut todo = vec![seed];
            while let Some(w) = todo.pop() {
                for &id in index.edges_of.get(&w).into_iter().flatten() {
                    if std::mem::replace(&mut seen[id], true) {
                        continue;
                    }
                    for &v in &self.dependency_edges[id] {
                        if !self.input_indices.contains(&v) && group_of.insert(v, group).is_none() {
                            todo.push(v);
                        }
                    }
                }
            }
        }
        for (id, issue) in self.abstracted_issues.iter().enumerate() {
            for w in &issue.wires {
                if let Some(&g) = group_of.get(w)
                    && groups[g].last() != Some(&id)
                {
                    groups[g].push(id);
                }
            }
        }
        let ids = targets
            .iter()
            .map(|w| group_of.get(w).copied().filter(|&g| !groups[g].is_empty()))
            .collect();
        (groups, ids)
    }

    /// The exact query for a target, i.e. the fixpoint of `target_constraints_at`.
    #[cfg(test)]
    pub(crate) fn target_constraints(&self, target: Witness) -> (Vec<Constraint>, Vec<Constraint>) {
        let query = self.target_constraints_at(target, usize::MAX);
        assert!(query.is_exact);
        (query.orig, query.alt)
    }

    /// Constraints for one target at abstraction level `depth`.
    ///
    /// Level 0 is the coarsest abstraction: the cone stops at every wire that
    /// propagation proved determined by the fixed inputs, keeping only the equality
    /// `x_s = y_s`. Each further level admits one more hop past that boundary,
    /// pulling the constraints that *define* those wires back in. The sequence
    /// is monotone and reaches the exact query in finitely many steps.
    ///
    /// Soundness (see docs/SOUNDNESS.md). Every level is an over-approximation:
    /// dropping constraints only adds solutions, and the `x_s = y_s`
    /// equalities are implied by the real system, so they remove none. Hence
    /// `UNSAT` at *any* level already proves the target unique. `SAT` proves
    /// nothing until the level is exact, which is what `is_exact` reports.
    ///
    /// This is what makes large circuits tractable without giving up
    /// correctness. A purely aggressive cut is fast but wrong — it reported the
    /// repository's own `verified_division_hint` example as `unsafe`, because
    /// `inverse * d = 1` (the proof that `d != 0`) lives outside the cone, and
    /// every Field division has that shape. A purely exact cone is right but
    /// hands the solver the whole circuit.
    pub(crate) fn target_constraints_at(&self, target: Witness, depth: usize) -> SlicedQuery {
        let signal = signal_for(target);
        let (component, is_exact) = self.layered_component(signal, depth);

        self.collect_groups(&component, is_exact)
    }

    /// A deliberately small query around `target`: only the constraint groups
    /// within `radius` hops of it, with the cone cut at everything already
    /// determined.
    ///
    /// This is an over-approximation twice over — constraints outside the
    /// window are dropped, and determined wires are cut — so `SAT` on it means
    /// nothing, while `UNSAT` proves the target unique. That asymmetry is the
    /// whole point: a small window is cheap to solve, and every `UNSAT` feeds
    /// straight back into the determined set, which shrinks the next window.
    ///
    /// It exists because the exact cone is useless for scaling here. Influence
    /// is undirected for a satisfiability question, so in a program where each
    /// value feeds the next the cone of *any* witness is the entire circuit,
    /// and a few dozen quadratic constraints in two copies already exhaust the
    /// finite-field solver. Every `Field`-to-integer cast Noir emits is a
    /// self-contained five-constraint gadget that a radius-2 window settles in
    /// milliseconds.
    pub(crate) fn local_window(&self, target: Witness, radius: usize) -> SlicedQuery {
        let signal = signal_for(target);
        let is_cut = |wire: usize| {
            wire != signal
                && (wire == 0
                    || self.constant_signals.contains_key(&wire)
                    || self.fixed_known_signals.contains(&wire))
        };

        // Breadth-first over the wire index: each round adds every uncut wire
        // of every edge that touches a wire added in the previous round, which
        // is the same set the full rescan per round produced.
        let index = self.wire_index();
        let mut window = BTreeSet::from([signal]);
        let mut frontier = vec![signal];
        for _ in 0..radius {
            let mut next = Vec::new();
            for wire in &frontier {
                for &edge in index.edges_of.get(wire).into_iter().flatten() {
                    for &other in &self.dependency_edges[edge] {
                        if !is_cut(other) && window.insert(other) {
                            next.push(other);
                        }
                    }
                }
            }
            if next.is_empty() {
                break;
            }
            frontier = next;
        }

        self.collect_groups(&window, false)
    }

    /// Emit the constraints of every group touching `component`, plus the
    /// global groups and the pins for any constant wire mentioned.
    fn collect_groups(&self, component: &BTreeSet<usize>, is_exact: bool) -> SlicedQuery {
        let mut orig = Vec::new();
        let mut alt = Vec::new();
        let mut pinned = BTreeSet::new();

        // Groups touching the component, in their original order.
        let index = self.wire_index();
        let touching = component
            .iter()
            .flat_map(|wire| index.groups_of.get(wire).into_iter().flatten().copied())
            .collect::<BTreeSet<usize>>();
        for group in touching
            .into_iter()
            .map(|position| &self.constraint_groups[position])
            .chain(&self.global_groups)
        {
            orig.extend(
                self.orig_constraints[group.orig_range.clone()]
                    .iter()
                    .cloned(),
            );
            alt.extend(
                self.alt_constraints[group.alt_range.clone()]
                    .iter()
                    .cloned(),
            );
            for wire in &group.wires {
                if self.constant_signals.contains_key(wire) {
                    pinned.insert(*wire);
                }
            }
        }

        // Re-pin every constant signal the sliced query still mentions. This is
        // the one cut that loses nothing: the wire has a single possible value
        // and it is restored explicitly.
        for wire in pinned {
            let value = &self.constant_signals[&wire];
            orig.push(Constraint::VarEq(format!("x{wire}"), value.clone()));
            if !self.input_indices.contains(&wire) {
                alt.push(Constraint::VarEq(format!("y{wire}"), value.clone()));
            }
        }

        SlicedQuery {
            orig,
            alt,
            is_exact,
        }
    }

    /// Record a wire as determined. Used by the refinement loop when a local
    /// query proves uniqueness; every later cut and window gets tighter.
    pub(crate) fn mark_determined(&mut self, signal: usize) {
        self.fixed_known_signals.insert(signal);
    }

    /// Witnesses propagation left open, in ACIR order.
    pub(crate) fn undetermined_witnesses(&self) -> Vec<Witness> {
        (1..self.witness_wire_limit)
            .filter(|wire| !self.fixed_known_signals.contains(wire))
            .map(|wire| Witness((wire - 1) as u32))
            .collect()
    }

    /// The wires the exact query for this target constrains. A divergence can
    /// only involve these, so a certificate only has to re-check the opcodes
    /// that touch them.
    pub(crate) fn exact_component(&self, target: Witness) -> BTreeSet<usize> {
        self.layered_component(signal_for(target), usize::MAX).0
    }

    /// The target's component when `depth` layers of determined wires may be
    /// traversed. Also reports whether the result already equals the exact
    /// component, i.e. whether the abstraction has converged.
    fn layered_component(&self, signal: usize, depth: usize) -> (BTreeSet<usize>, bool) {
        // Entering a determined wire costs one layer. Exhaust the free
        // closure first, so each hyperedge is expanded at its minimum depth.
        let index = self.wire_index();
        let hard = |w: usize| w == 0 || self.constant_signals.contains_key(&w);
        let mut component = BTreeSet::new();
        if hard(signal) {
            return (component, true);
        }
        let mut reached = std::collections::HashSet::from([signal]);
        let mut seen = std::collections::HashSet::new();
        let mut layer = vec![signal];
        let mut level = 0;
        loop {
            let mut boundary = Vec::new();
            while let Some(w) = layer.pop() {
                component.insert(w);
                for &id in index.edges_of.get(&w).into_iter().flatten() {
                    if !seen.insert(id) {
                        continue;
                    }
                    for &v in &self.dependency_edges[id] {
                        if hard(v) || !reached.insert(v) {
                            continue;
                        }
                        if self.fixed_known_signals.contains(&v) {
                            boundary.push(v);
                        } else {
                            layer.push(v);
                        }
                    }
                }
            }
            if boundary.is_empty() {
                return (component, true);
            }
            if level == depth {
                return (component, false);
            }
            level += 1;
            layer = boundary;
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use crate::translate::{ModelOptions, build_model};

    // Direct rescan oracle: alternate free closure and admission of all
    // determined wires on the boundary, with constants permanently cut.
    fn reference(m: &AcirModel, seed: usize, depth: usize) -> (BTreeSet<usize>, bool) {
        let mut cut = m.fixed_known_signals.clone();
        cut.remove(&seed);
        let mut c = BTreeSet::new();
        if seed == 0 || m.constant_signals.contains_key(&seed) {
            return (c, true);
        }
        c.insert(seed);
        for layer in 0..=depth {
            loop {
                let n = c.len();
                for e in &m.dependency_edges {
                    if e.iter().any(|v| c.contains(v)) {
                        c.extend(e.iter().copied().filter(|v| {
                            *v != 0 && !m.constant_signals.contains_key(v) && !cut.contains(v)
                        }));
                    }
                }
                if n == c.len() {
                    break;
                }
            }
            let n = cut.len();
            for e in &m.dependency_edges {
                if e.iter().any(|v| c.contains(v)) {
                    for v in e {
                        if *v != 0 && !m.constant_signals.contains_key(v) {
                            cut.remove(v);
                        }
                    }
                }
            }
            if cut.len() == n {
                return (c, true);
            }
            if depth == layer {
                return (c, false);
            }
        }
        unreachable!()
    }
    #[test]
    fn layered_frontiers_match_rescan_after_refinement() {
        let mut m = build_model(&Default::default(), ModelOptions::default());
        m.dependency_edges = vec![
            vec![5, 6, 7],
            vec![4, 5],
            vec![3, 4],
            vec![1, 2, 3],
            vec![2, 8],
            vec![8, 6],
            vec![0, 9],
            vec![9, 1],
            vec![7, 7],
        ];
        m.constant_signals.insert(9, 0u32.into());
        for mask in 0..256u32 {
            m.fixed_known_signals = (1..=8).filter(|i| mask & (1 << (i - 1)) != 0).collect();
            for seed in [1, 5, 9, 10] {
                for depth in [0, 1, 2, usize::MAX] {
                    assert_eq!(m.layered_component(seed, depth), reference(&m, seed, depth));
                }
            }
        }
    }
    #[test]
    fn notes_do_not_cross_shared_inputs() {
        let mut m = build_model(&Default::default(), ModelOptions::default());
        m.input_indices.insert(2);
        m.dependency_edges = vec![vec![1, 2], vec![2, 3, 4], vec![4, 5]];
        for wires in [vec![1], vec![2], vec![3, 4], vec![5]] {
            m.abstracted_issues.push(super::super::AbstractionIssue {
                wires,
                reason: String::new(),
            });
        }
        let (groups, ids) = m.abstraction_groups(&[5, 1, 2, 4, 8]);
        assert_eq!(groups, vec![vec![2, 3], vec![0], vec![]]);
        assert_eq!(ids, vec![Some(0), Some(1), None, Some(0), None]);
    }
}
