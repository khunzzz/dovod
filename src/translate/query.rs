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

    /// Determinism-abstraction issues that lie in this target's cone. A verdict
    /// for such a target is computed under the abstraction: `verified` stays
    /// sound, but `unsafe` may be spurious (see docs/SOUNDNESS.md). The caller
    /// surfaces these as caveats rather than blocking the scan.
    pub(crate) fn abstraction_reasons_for_target(&self, target: Witness) -> Vec<String> {
        if self.abstracted_issues.is_empty() {
            return Vec::new();
        }
        let component = self.dependency_component(signal_for(target));

        self.abstracted_issues
            .iter()
            .filter(|issue| issue.wires.iter().any(|wire| component.contains(wire)))
            .map(|issue| issue.reason.clone())
            .collect()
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
        // Constant wires are cut at every level: they are re-pinned by value,
        // so nothing is lost and nothing needs refining.
        let mut hard_cut = BTreeSet::new();
        hard_cut.insert(0);
        hard_cut.extend(self.constant_signals.keys().copied());

        let mut soft_cut = self
            .fixed_known_signals
            .difference(&hard_cut)
            .copied()
            .collect::<BTreeSet<_>>();
        soft_cut.remove(&signal);

        let mut component = BTreeSet::new();
        for _ in 0..=depth {
            // Whether *this* round's component is computed without cutting any
            // determined wire. It has to be decided before the refinement step
            // below, since that step mutates `soft_cut` for the next round.
            let exact = soft_cut.is_empty();
            let mut cut = hard_cut.clone();
            cut.extend(soft_cut.iter().copied());
            component = self.dependency_component_cut(signal, &cut);
            if exact {
                return (component, true);
            }
            // Refine: admit the determined wires that sit on the cone's
            // boundary, so the next round pulls in the constraints that give
            // them their value.
            let boundary = self
                .dependency_edges
                .iter()
                .filter(|edge| edge.iter().any(|wire| component.contains(wire)))
                .flat_map(|edge| edge.iter().copied())
                .filter(|wire| soft_cut.contains(wire))
                .collect::<Vec<_>>();
            if boundary.is_empty() {
                // No determined wire touches the cone, so admitting more of
                // them cannot grow it: this component is already the exact one.
                return (component, true);
            }
            for wire in boundary {
                soft_cut.remove(&wire);
            }
        }

        (component, false)
    }

    fn dependency_component(&self, target: usize) -> BTreeSet<usize> {
        self.dependency_component_cut(target, &self.input_indices)
    }

    fn dependency_component_cut(
        &self,
        target: usize,
        cut_set: &BTreeSet<usize>,
    ) -> BTreeSet<usize> {
        let mut component = BTreeSet::new();
        if cut_set.contains(&target) {
            return component;
        }

        component.insert(target);
        let mut changed = true;
        while changed {
            changed = false;
            for edge in &self.dependency_edges {
                if !edge.iter().any(|wire| component.contains(wire)) {
                    continue;
                }
                for wire in edge {
                    if !cut_set.contains(wire) && component.insert(*wire) {
                        changed = true;
                    }
                }
            }
        }

        component
    }
}
