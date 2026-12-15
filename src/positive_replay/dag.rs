//! Fixed positive corpus only. Different actual arguments never share a result.
use super::*;
use std::collections::BTreeSet;
mod classes;
pub(crate) mod graph;
mod templates;
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
#[serde(untagged)]
enum Step {
    Row {
        out: u32,
        add: i32,
        linear: Vec<(i32, u32)>,
        square: Vec<u32>,
    },
    Call {
        rule: usize,
        args: Vec<u32>,
        outs: Vec<u32>,
    },
}
#[derive(Clone, Debug, PartialEq, Eq, PartialOrd, Ord, Serialize)]
struct Rule {
    arity: u32,
    steps: Vec<Step>,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
struct Binding {
    id: String,
    sha: String,
    refs: Vec<usize>,
}
#[derive(Debug, PartialEq, Eq, Serialize)]
struct Proof {
    version: &'static str,
    rules: Vec<Rule>,
    programs: Vec<Binding>,
}
fn signed(x: F) -> Result<i32> {
    if let Ok(a) = i32::try_from(crate::field::to_biguint(x)) {
        return Ok(a);
    }
    let a = i32::try_from(crate::field::to_biguint(-x))
        .map_err(|_| eyre!("outside signed coefficients"))?;
    Ok(-a)
}
// On this fixed corpus every row defines exactly one fresh coordinate.
fn extract(entry: &Reference, i: usize, refs: &[usize]) -> Result<Rule> {
    let f = &entry.bytecode.functions[i];
    let n = f.return_values.indices().len() as u32;
    let privs: Vec<_> = f
        .private_parameters
        .iter()
        .map(|w| w.witness_index())
        .collect();
    let pubids = f.public_parameters.indices();
    let args: Vec<_> = (0..n).collect();
    ensure!(
        (1..=2).contains(&n)
            && f.return_values.indices() == (n..2 * n).collect::<Vec<_>>()
            && if i == 0 {
                privs.is_empty() && pubids == args
            } else {
                privs == args && pubids.is_empty()
            },
        "interface"
    );
    let mut known: BTreeSet<_> = args.into_iter().collect();
    let mut steps = Vec::new();
    for op in &f.opcodes {
        match op {
            Opcode::Call {
                id,
                inputs,
                outputs,
                predicate,
            } => {
                let j = id.as_usize();
                ensure!(
                    j > i
                        && j < refs.len()
                        && predicate.q_c == F::one()
                        && predicate.linear_combinations.is_empty()
                        && predicate.mul_terms.is_empty(),
                    "call binding"
                );
                let args = inputs.iter().map(|w| w.witness_index()).collect();
                let outs: Vec<_> = outputs.iter().map(|w| w.witness_index()).collect();
                known.extend(outs.iter().copied());
                steps.push(Step::Call {
                    rule: refs[j],
                    args,
                    outs,
                });
            }
            Opcode::AssertZero(eq) => {
                let mut pivot = None;
                let mut terms = vec![];
                for &(a, w) in &eq.linear_combinations {
                    let x = w.witness_index();
                    if known.contains(&x) {
                        terms.push((a, x));
                    } else {
                        ensure!(pivot.replace((a, x)).is_none(), "multiple pivots");
                    }
                }
                let (a, out) = pivot.ok_or_else(|| eyre!("missing pivot"))?;
                ensure!(a != F::zero(), "zero pivot");
                let scale = -a.inverse();
                let mut linear = terms
                    .into_iter()
                    .map(|(v, x)| Ok((signed(v * scale)?, x)))
                    .collect::<Result<Vec<_>>>()?;
                linear.sort_unstable_by_key(|q| q.1);
                let mut square = Vec::new();
                for &(v, x, y) in &eq.mul_terms {
                    ensure!(x == y && v * scale == F::one(), "non-unit square");
                    square.push(x.witness_index());
                }
                known.insert(out);
                steps.push(Step::Row {
                    out,
                    add: signed(eq.q_c * scale)?,
                    linear,
                    square,
                });
            }
            _ => bail!("outside closed algebra"),
        }
    }
    Ok(Rule { arity: n, steps })
}
// Local proof under an explicit hypothesis for each child; no values are memoized.
fn local(r: &Rule, all: &[Rule]) -> Result<()> {
    let n = r.arity;
    ensure!((1..=2).contains(&n), "arity");
    let mut known: BTreeSet<_> = (0..n).collect();
    for op in &r.steps {
        match op {
            Step::Call { rule, args, outs } => {
                let a = all.get(*rule).ok_or_else(|| eyre!("child"))?.arity as usize;
                ensure!(
                    args.len() == a && outs.len() == a && args.iter().all(|x| known.contains(x)),
                    "call args"
                );
                for &w in outs {
                    ensure!(known.insert(w), "call output");
                }
            }
            Step::Row {
                out,
                linear,
                square,
                ..
            } => {
                ensure!(
                    linear.iter().all(|&(a, x)| a != 0 && known.contains(&x))
                        && square.iter().all(|x| known.contains(x))
                        && square.len() <= 1,
                    "row args"
                );
                ensure!(known.insert(*out), "row output");
            }
        }
    }
    ensure!((n..2 * n).all(|w| known.contains(&w)), "missing returns");
    Ok(())
}
fn validate(all: &[Rule], jobs: u8) -> Result<()> {
    ensure!(
        !all.is_empty() && (1..=2).contains(&jobs),
        "invalid jobs or empty"
    );
    let lane = |k| {
        all.iter()
            .skip(k)
            .step_by(jobs as usize)
            .try_for_each(|r| local(r, all))
    };
    if jobs == 1 {
        lane(0)?;
    } else {
        std::thread::scope(|s| -> Result<()> {
            let task = s.spawn(|| lane(1));
            let first = lane(0);
            task.join().map_err(|_| eyre!("worker failed"))??;
            first
        })?;
    }
    for (i, r) in all.iter().enumerate() {
        for op in &r.steps {
            if let Step::Call { rule, .. } = op {
                ensure!(*rule < i, "not a closed hypothesis");
            }
        }
    }
    Ok(())
}
fn assemble() -> Result<Proof> {
    let mut entries = catalog()?;
    entries.extend(controls()?);
    let deep: Vec<Reference> = serde_json::from_str(include_str!("deep.json"))?;
    entries.extend(deep);
    ensure!(entries.len() == 80, "missing controls");
    let mut rules = vec![];
    let mut programs = vec![];
    let mut keys = BTreeMap::<Rule, usize>::new();
    let mut ids = BTreeSet::new();
    let mut digests = BTreeSet::new();
    for e in entries {
        ensure!(
            e.bytecode.unconstrained_functions.is_empty()
                && ids.insert(e.id.clone())
                && digests.insert(e.sha.clone()),
            "unexpected entry"
        );
        let size = e.bytecode.functions.len();
        ensure!((2..=10).contains(&size), "program size");
        let mut refs = vec![usize::MAX; size];
        for i in (0..size).rev() {
            let body = extract(&e, i, &refs)?;
            let index = if let Some(k) = keys.get(&body) {
                *k
            } else {
                let k = rules.len();
                keys.insert(body.clone(), k);
                rules.push(body);
                k
            };
            refs[i] = index;
        }
        programs.push(Binding {
            id: e.id,
            sha: e.sha,
            refs,
        });
    }
    Ok(Proof {
        version: VERSION,
        rules,
        programs,
    })
}
fn build(jobs: u8) -> Result<Proof> {
    let proof = assemble()?;
    validate(&proof.rules, jobs)?;
    Ok(proof)
}
pub(crate) fn run(jobs: u8, templates: bool, classes: bool, reuse: bool) -> Result<()> {
    ensure!(!(templates && classes), "conflicting proof views");
    ensure!(!reuse || classes, "reuse requires classes");
    let text = if reuse {
        serde_json::to_string(&classes::with_reuse(&build(jobs)?, jobs)?)?
    } else if classes {
        serde_json::to_string(&classes::packet(&build(jobs)?, jobs)?)?
    } else if templates {
        templates::encode(assemble()?, jobs)?
    } else {
        serde_json::to_string(&build(jobs)?)?
    };
    println!("{text}");
    Ok(())
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn graph_cli() {
        use clap::Parser;
        let parsed = crate::cli::Cli::try_parse_from(["dovod", "graph", "--format", "terminal"]);
        assert!(parsed.is_ok(), "{}", parsed.unwrap_err());
    }
    #[test]
    fn reproducible() {
        let x = build(1).unwrap();
        assert_eq!(x, build(2).unwrap());
        assert_eq!(x.programs.len(), 80);
        assert!(build(0).is_err());
    }
    #[test]
    fn reject_forward() {
        let mut x = build(1).unwrap();
        let n = x.rules.len();
        let mut touched = false;
        for r in &mut x.rules {
            for op in &mut r.steps {
                if let Step::Call { rule, .. } = op {
                    *rule = n;
                    touched = true;
                    break;
                }
            }
        }
        assert!(touched);
        assert!(validate(&x.rules, 2).is_err());
    }
    #[test]
    fn reject_wrong_argument() {
        let mut x = build(1).unwrap();
        for r in &mut x.rules {
            for op in &mut r.steps {
                if let Step::Call { args, .. } = op {
                    args[0] = 100;
                    assert!(validate(&x.rules, 1).is_err());
                    return;
                }
            }
        }
        panic!()
    }
}
