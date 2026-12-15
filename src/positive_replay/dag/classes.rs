//! Equal expressions certify an upper bound, distinct evaluations a lower bound.
//! Only the validated embedded DAG is admitted. Never compare different arities.
use super::{Proof, Rule, Step};
use crate::field::to_biguint;
use acir::{AcirField, FieldElement as F};
use color_eyre::eyre::{Result, ensure, eyre};
use num_bigint::BigUint;
use serde::Serialize;
use std::collections::{BTreeMap, BTreeSet};

type Key = Vec<(usize, BigUint)>;
type Env = BTreeMap<u32, Form>;

struct Previous<'a> {
    rule: usize,
    env: &'a Env,
    logical_calls: usize,
}

fn identity(parent: u32, child: u32, args: &[u32]) -> bool {
    parent == child && args.iter().copied().eq(0..parent)
}

// Basis zero is one, 1 and 2 are local variables. Interned squares start at 3.
#[derive(Clone)]
struct Form {
    terms: BTreeMap<usize, F>,
    value: F,
}

impl Form {
    fn basis(i: usize, value: F) -> Self {
        Self {
            terms: BTreeMap::from([(i, F::one())]),
            value,
        }
    }
    fn constant(value: F) -> Self {
        let mut terms = BTreeMap::new();
        if value != F::zero() {
            terms.insert(0, value);
        }
        Self { terms, value }
    }
    fn key(&self) -> Key {
        self.terms
            .iter()
            .map(|(&i, &x)| (i, to_biguint(x)))
            .collect()
    }
    fn add(&mut self, k: F, x: &Self) {
        self.value += k * x.value;
        for (&i, &a) in &x.terms {
            let v = self.terms.entry(i).or_insert_with(F::zero);
            *v += k * a;
            if *v == F::zero() {
                self.terms.remove(&i);
            }
        }
    }
}

#[derive(Default)]
struct Algebra {
    squares: BTreeMap<Key, usize>,
    calls: usize,
    hits: usize,
    saved: usize,
}

impl Algebra {
    fn square(&mut self, x: &Form) -> Form {
        let value = x.value * x.value;
        if x.terms.keys().all(|i| *i == 0) {
            return Form::constant(value);
        }
        let fresh = self.squares.len() + 3;
        Form::basis(*self.squares.entry(x.key()).or_insert(fresh), value)
    }

    // Only a root starts on the canonical tuple. Never forward `previous`
    // to recursive calls: their local indices refer to different forms.
    fn apply(
        &mut self,
        rules: &[Rule],
        k: usize,
        args: Vec<Form>,
        previous: Option<Previous<'_>>,
    ) -> Result<Env> {
        let r = &rules[k];
        ensure!(args.len() == r.arity as usize, "arity");
        let mut env: Env = (0u32..).zip(args).collect();
        for step in &r.steps {
            match step {
                Step::Row {
                    out,
                    linear,
                    add,
                    square,
                } => {
                    let mut y = Form::constant(F::from(*add));
                    for (a, w) in linear {
                        y.add(F::from(*a), &env[w]);
                    }
                    for w in square {
                        y.add(F::one(), &self.square(&env[w]));
                    }
                    ensure!(env.insert(*out, y).is_none(), "duplicate assignment");
                }
                Step::Call { rule, args, outs } => {
                    ensure!(*rule < k, "non-descending edge");
                    let n = rules[*rule].arity;
                    ensure!(outs.len() == n as usize, "return count");
                    let fresh;
                    let sub = if let Some(prev) = previous
                        .as_ref()
                        .filter(|prev| prev.rule == *rule && identity(r.arity, n, args))
                    {
                        self.hits += 1;
                        self.saved += 1 + prev.logical_calls;
                        prev.env
                    } else {
                        self.calls += 1;
                        let inputs = args.iter().map(|w| env[w].clone()).collect();
                        fresh = self.apply(rules, *rule, inputs, None)?;
                        &fresh
                    };
                    for (&w, j) in outs.iter().zip(n..2 * n) {
                        ensure!(
                            env.insert(w, sub[&j].clone()).is_none(),
                            "duplicate call output"
                        );
                    }
                }
            }
        }
        Ok(env)
    }
}

#[derive(Debug, PartialEq, Eq, Serialize)]
struct Row {
    wire: String,
    function: usize,
    witness: u32,
    rule: usize,
    step: usize,
    class: usize,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
struct Representative {
    first: usize,
    value: String,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
struct Reuse {
    expanded: usize,
    hits: usize,
    saved: usize,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
struct Group {
    point: Vec<u32>,
    roots: usize,
    unshared_roots: usize,
    calls: usize,
    unshared_calls: usize,
    squares: usize,
    rows: Vec<Row>,
    representatives: Vec<Representative>,
    #[serde(skip_serializing_if = "Option::is_none")]
    reuse: Option<Reuse>,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
pub(super) struct Packet {
    version: &'static str,
    groups: [Group; 2],
}

impl Packet {
    pub(super) fn totals(&self) -> (usize, usize) {
        (
            self.groups.iter().map(|g| g.rows.len()).sum(),
            self.groups.iter().map(|g| g.representatives.len()).sum(),
        )
    }

    pub(super) fn labels(&self, sha: &str) -> BTreeMap<(usize, u32), String> {
        let mut labels = BTreeMap::new();
        for group in &self.groups {
            for row in group.rows.iter().filter(|r| r.wire == sha) {
                labels.insert(
                    (row.function, row.witness),
                    format!("C{}.{}", group.point.len(), row.class),
                );
            }
        }
        labels
    }
}

fn group(p: &Proof, point: &[u32]) -> Result<Group> {
    compute_group(p, point, false)
}

fn compute_group(p: &Proof, point: &[u32], reuse: bool) -> Result<Group> {
    let n = point.len() as u32;
    ensure!((1..=2).contains(&n), "local point");
    let mut sites = BTreeMap::new();
    let mut multiplicities = BTreeMap::new();
    for b in &p.programs {
        for (f, &k) in b.refs.iter().enumerate().skip(1) {
            let r = &p.rules[k];
            if r.arity != n {
                continue;
            }
            let mut used = false;
            for (j, s) in r.steps.iter().enumerate() {
                let outs = match s {
                    Step::Call { outs, .. } => outs.as_slice(),
                    Step::Row { out, .. } => std::slice::from_ref(out),
                };
                for &w in outs.iter().filter(|&&w| w >= 2 * n) {
                    ensure!(matches!(s, Step::Call { .. }), "outside helper family");
                    ensure!(
                        sites.insert((b.sha.clone(), f, w), (k, j)).is_none(),
                        "duplicate position"
                    );
                    used = true;
                }
            }
            if used {
                *multiplicities.entry(k).or_insert(0usize) += 1;
            }
        }
    }
    ensure!(!sites.is_empty(), "empty arity");
    let mut algebra = Algebra::default();
    let mut envs = BTreeMap::new();
    let mut unshared_calls = 0;
    let mut last_cost = 0;
    for (&k, &count) in &multiplicities {
        let before = algebra.calls + algebra.saved;
        let args = point
            .iter()
            .enumerate()
            .map(|(i, &x)| Form::basis(i + 1, F::from(x)))
            .collect();
        let previous = if reuse {
            envs.last_key_value().map(|(&rule, env)| Previous {
                rule,
                env,
                logical_calls: last_cost,
            })
        } else {
            None
        };
        let env = algebra.apply(&p.rules, k, args, previous)?;
        envs.insert(k, env);
        last_cost = algebra.calls + algebra.saved - before;
        unshared_calls += last_cost * count;
    }
    let mut classes = BTreeMap::new();
    let mut images = BTreeSet::new();
    let mut rows = Vec::new();
    let mut representatives = Vec::<Representative>::new();
    for ((wire, function, witness), (rule, step)) in sites {
        let x = &envs[&rule][&witness];
        let value = to_biguint(x.value).to_string();
        let next = representatives.len();
        let class = *classes.entry(x.key()).or_insert(next);
        if class == next {
            ensure!(
                images.insert(value.clone()),
                "point does not distinguish formal classes"
            );
            representatives.push(Representative {
                first: rows.len(),
                value,
            });
        } else {
            ensure!(
                representatives[class].value == value,
                "inconsistent evaluation"
            );
        }
        rows.push(Row {
            wire,
            function,
            witness,
            rule,
            step,
            class,
        });
    }
    Ok(Group {
        point: point.to_vec(),
        roots: envs.len(),
        unshared_roots: multiplicities.values().sum(),
        calls: algebra.calls + algebra.saved,
        unshared_calls,
        squares: algebra.squares.len(),
        rows,
        representatives,
        reuse: reuse.then_some(Reuse {
            expanded: algebra.calls,
            hits: algebra.hits,
            saved: algebra.saved,
        }),
    })
}

pub(super) fn packet(p: &Proof, jobs: u8) -> Result<Packet> {
    assemble_packet(p, jobs, group)
}

pub(super) fn with_reuse(p: &Proof, jobs: u8) -> Result<Packet> {
    assemble_packet(p, jobs, |proof, point| compute_group(proof, point, true))
}

fn assemble_packet(
    p: &Proof,
    jobs: u8,
    group: fn(&Proof, &[u32]) -> Result<Group>,
) -> Result<Packet> {
    ensure!((1..=2).contains(&jobs), "class jobs");
    let groups = if jobs == 1 {
        [group(p, &[0])?, group(p, &[0, 1])?]
    } else {
        std::thread::scope(|scope| -> Result<_> {
            let other = scope.spawn(|| group(p, &[0, 1]));
            let first = group(p, &[0]);
            let second = other.join().map_err(|_| eyre!("class worker failed"))?;
            Ok([first?, second?])
        })?
    };
    Ok(Packet {
        version: p.version,
        groups,
    })
}

#[cfg(test)]
mod tests;
