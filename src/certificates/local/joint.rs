//! Joint observations across ACIR calls. Paths are opcode positions from
//! the root to an AssertZero, never function IDs or private witness numbers.
//! Each occurrence has fresh locals, even for identical arguments.
mod copies;

use super::{
    BTreeMap, BTreeSet, Circuit, CliFixedMode, F, Known, Opcode, Step, Trace, Witness, combination,
};
use crate::translate::circuit_witnesses;
use acir::{AcirField, circuit::Program};
use color_eyre::eyre::{Result, ensure, eyre};
use std::cell::OnceCell;

pub(super) type Sources = Vec<(Vec<usize>, String)>;

pub(super) struct Calls<'a> {
    program: &'a Program<F>,
    root: usize,
    fixed: CliFixedMode,
    expanded: OnceCell<Option<Expansion>>,
}

impl<'a> Calls<'a> {
    pub(super) fn new(program: &'a Program<F>, root: usize, fixed: CliFixedMode) -> Self {
        Self {
            program,
            root,
            fixed,
            expanded: OnceCell::new(),
        }
    }

    fn expansion(&self, known: &mut Known) -> Option<&Expansion> {
        let data = self
            .expanded
            .get_or_init(|| Expansion::build(self.program, self.root, self.fixed))
            .as_ref()?;
        // These symbols never collide with wires in the root. A guarded
        // formal input equals the argument when active and zero otherwise.
        if data
            .guarded
            .first()
            .is_some_and(|w| !known.wires.contains(w))
        {
            known.wires.extend(data.guarded.iter().copied());
        }
        Some(data)
    }

    pub(super) fn find(
        &self,
        known: &mut Known,
        pending: &BTreeSet<Witness>,
        fuel: &mut usize,
    ) -> Vec<(Witness, Step)> {
        let Some(data) = self.expansion(known) else {
            return vec![];
        };
        combination::find(&data.rows, known, pending, fuel)
            .into_iter()
            .filter_map(|(w, step)| {
                if w > data.last_root {
                    return None;
                }
                let Step::Combination { combination } = step else {
                    unreachable!()
                };
                let joint = combination
                    .into_iter()
                    .map(|(i, k)| (data.paths[i].clone(), k))
                    .collect();
                Some((w, Step::Joint { joint }))
            })
            .collect()
    }

    pub(super) fn check(
        &self,
        known: &mut Known,
        sources: &Sources,
        trace: Option<&Trace>,
    ) -> Result<Witness> {
        ensure!(
            (1..=combination::MAX_SOURCES).contains(&sources.len()),
            "invalid joint size"
        );
        let data = self
            .expansion(known)
            .ok_or_else(|| eyre!("unavailable call expansion"))?;
        let mut rows = Vec::with_capacity(sources.len());
        for (path, k) in sources {
            let i = data
                .paths
                .binary_search(path)
                .map_err(|_| eyre!("invalid joint opcode path"))?;
            rows.push((i, k.clone()));
        }
        let w = combination::check(&data.rows, known, &rows, None)?;
        ensure!(
            w <= data.last_root,
            "joint step must establish a caller witness"
        );
        if let Some(t) = trace {
            for (path, k) in sources {
                t.log(4, "joint", format_args!("path {path:?} weight {k}"));
            }
            t.log(
                4,
                "joint",
                format_args!("checked call equations => Δw{} = 0", w.0),
            );
        }
        Ok(w)
    }
}

struct Expansion {
    rows: Circuit<F>,
    paths: Vec<Vec<usize>>,
    last_root: Witness,
    next: Witness,
    guarded: Vec<Witness>,
    conditional_sites: BTreeSet<usize>,
    ports: BTreeSet<Witness>,
    budget: usize,
}

impl Expansion {
    fn build(p: &Program<F>, root: usize, fixed: CliFixedMode) -> Option<Self> {
        let c = p.functions.get(root)?;
        if c.opcodes.len() > 65_536 {
            return None;
        }
        let last_root = *circuit_witnesses(c).last()?;
        let common = match fixed {
            CliFixedMode::Public => c.public_parameters.0.clone(),
            CliFixedMode::AllParams => c.circuit_arguments(),
        };
        let mut data = Self {
            rows: Circuit::default(),
            paths: vec![],
            last_root,
            next: last_root,
            guarded: vec![],
            conditional_sites: BTreeSet::new(),
            ports: BTreeSet::new(),
            budget: 250_000,
        };
        data.visit(p, &common, &mut vec![root], &mut vec![], BTreeMap::new())?;
        if !data.paths.iter().any(|path| path.len() > 1) {
            return None;
        }
        copies::normalize_products(&mut data);
        Some(data)
    }

    fn fresh(&mut self) -> Option<Witness> {
        self.next = Witness(self.next.0.checked_add(1)?);
        Some(self.next)
    }

    fn bind(
        &mut self,
        w: Witness,
        top: bool,
        names: &mut BTreeMap<Witness, Witness>,
    ) -> Option<Witness> {
        if top {
            return Some(w);
        }
        if let Some(&v) = names.get(&w) {
            return Some(v);
        }
        let v = self.fresh()?;
        names.insert(w, v);
        Some(v)
    }

    fn visit(
        &mut self,
        p: &Program<F>,
        common: &BTreeSet<Witness>,
        stack: &mut Vec<usize>,
        path: &mut Vec<usize>,
        mut names: BTreeMap<Witness, Witness>,
    ) -> Option<()> {
        let c = p.functions.get(*stack.last()?)?;
        let top = path.is_empty();
        self.budget = self.budget.checked_sub(c.opcodes.len())?;
        for (site, op) in c.opcodes.iter().enumerate() {
            match op {
                Opcode::AssertZero(e) => {
                    let width = e.linear_combinations.len() + e.mul_terms.len();
                    if width > 64 {
                        continue;
                    }
                    self.budget = self.budget.checked_sub(width)?;
                    let mut row = e.clone();
                    for (_, x) in &mut row.linear_combinations {
                        *x = self.bind(*x, top, &mut names)?;
                    }
                    for (_, x, y) in &mut row.mul_terms {
                        *x = self.bind(*x, top, &mut names)?;
                        *y = self.bind(*y, top, &mut names)?;
                    }
                    path.push(site);
                    self.paths.push(path.clone());
                    path.pop();
                    self.rows.opcodes.push(Opcode::AssertZero(row));
                }
                Opcode::Call {
                    id,
                    inputs,
                    outputs,
                    predicate,
                } => {
                    let child = id.as_usize();
                    if child == 0 || path.len() >= 16 || stack.contains(&child) {
                        continue;
                    }
                    let Some(fun) = p.functions.get(child) else {
                        continue;
                    };
                    self.budget = self.budget.checked_sub(
                        1 + inputs.len()
                            + outputs.len()
                            + predicate.linear_combinations.len()
                            + predicate.mul_terms.len(),
                    )?;
                    if fun.public_parameters.0.len() + fun.private_parameters.len() != inputs.len()
                        || fun.return_values.0.len() != outputs.len()
                        || !fun.public_parameters.0.is_disjoint(&fun.private_parameters)
                        || !fun
                            .circuit_arguments()
                            .iter()
                            .enumerate()
                            .all(|(i, w)| w.0 as usize == i)
                        || fun
                            .return_values
                            .0
                            .iter()
                            .any(|w| (w.0 as usize) < inputs.len())
                    {
                        continue;
                    }
                    let active = predicate.linear_combinations.is_empty()
                        && predicate.mul_terms.is_empty()
                        && predicate.q_c == F::one();
                    // For a conditional top-level call both runs must agree
                    // on activation and arguments. When inactive set all child
                    // symbols to zero. Differences of equations still vanish,
                    // and homogeneous copies are valid in each execution.
                    if !(active
                        || top
                            && inputs.iter().all(|w| common.contains(w))
                            && predicate
                                .linear_combinations
                                .iter()
                                .all(|(_, w)| common.contains(w))
                            && predicate
                                .mul_terms
                                .iter()
                                .all(|(_, x, y)| common.contains(x) && common.contains(y)))
                    {
                        continue;
                    }
                    if !active {
                        self.conditional_sites.insert(site);
                    }
                    let mut local = BTreeMap::new();
                    for (i, &w) in inputs.iter().enumerate() {
                        let value = if active {
                            self.bind(w, top, &mut names)?
                        } else {
                            let v = self.fresh()?;
                            self.guarded.push(v);
                            v
                        };
                        local.insert(Witness(i as u32), value);
                    }
                    for (&lane, &w) in fun.return_values.0.iter().zip(outputs) {
                        local.insert(lane, self.bind(w, top, &mut names)?);
                    }
                    self.ports.extend(local.values().copied());
                    stack.push(child);
                    path.push(site);
                    self.visit(p, common, stack, path, local)?;
                    path.pop();
                    stack.pop();
                }
                _ => {}
            }
        }
        Some(())
    }
}
