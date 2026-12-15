//! Closed proofs only. A template has no constants or callee identities.
use super::*;
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize)]
#[serde(untagged)]
enum Shape {
    Row {
        out: u32,
        linear: Vec<u32>,
        square: Vec<u32>,
    },
    Call {
        args: Vec<u32>,
        outs: Vec<u32>,
    },
}
#[derive(Debug, Clone, PartialEq, Eq, PartialOrd, Ord, Serialize)]
struct Template {
    arity: u32,
    steps: Vec<Shape>,
}
#[derive(Debug, Serialize)]
struct Instance(usize, Vec<i32>, Vec<usize>);
#[derive(Serialize)]
struct Packet {
    version: &'static str,
    templates: Vec<Template>,
    instances: Vec<Instance>,
    programs: Vec<Binding>,
}
fn pack(rules: &[Rule]) -> Result<(Vec<Template>, Vec<Instance>)> {
    ensure!(!rules.is_empty(), "empty packet");
    let mut table = Vec::new();
    let mut ids = BTreeMap::new();
    let mut list = Vec::new();
    for r in rules {
        let mut coeff = vec![];
        let mut calls = vec![];
        let mut steps = vec![];
        for op in &r.steps {
            steps.push(match op {
                Step::Row {
                    out,
                    add,
                    linear,
                    square,
                } => {
                    coeff.push(*add);
                    coeff.extend(linear.iter().map(|p| p.0));
                    Shape::Row {
                        out: *out,
                        linear: linear.iter().map(|p| p.1).collect(),
                        square: square.clone(),
                    }
                }
                Step::Call { rule, args, outs } => {
                    calls.push(*rule);
                    Shape::Call {
                        args: args.clone(),
                        outs: outs.clone(),
                    }
                }
            });
        }
        let key = Template {
            arity: r.arity,
            steps,
        };
        let slot = *ids.entry(key.clone()).or_insert_with(|| {
            table.push(key);
            table.len() - 1
        });
        list.push(Instance(slot, coeff, calls));
    }
    Ok((table, list))
}
// Quantify over additive and linear coefficients and total child maps of matching type.
fn universal(t: &Template) -> Result<()> {
    let n = t.arity;
    ensure!((1..=2).contains(&n), "template arity");
    let mut known: BTreeSet<_> = (0..n).collect();
    for op in &t.steps {
        match op {
            Shape::Row {
                out,
                linear,
                square,
            } => {
                ensure!(
                    square.len() <= 1 && linear.iter().chain(square).all(|v| known.contains(v)),
                    "row dependencies"
                );
                ensure!(known.insert(*out), "duplicate row");
            }
            Shape::Call { args, outs } => {
                ensure!(
                    (1..=2).contains(&args.len())
                        && args.len() == outs.len()
                        && args.iter().all(|v| known.contains(v)),
                    "call shape"
                );
                for w in outs {
                    ensure!(known.insert(*w), "duplicate call slot");
                }
            }
        }
    }
    ensure!((n..2 * n).all(|v| known.contains(&v)), "unbound return");
    Ok(())
}
fn bind(t: &Template, v: &Instance, prior: &[Rule]) -> Result<Rule> {
    let mut numbers = v.1.iter().copied();
    let mut children = v.2.iter().copied();
    let mut steps = vec![];
    for op in &t.steps {
        steps.push(match op {
            Shape::Row {
                out,
                linear,
                square,
            } => {
                let add = numbers.next().ok_or_else(|| eyre!("missing constant"))?;
                let mut terms = Vec::new();
                for &w in linear {
                    let a = numbers.next().ok_or_else(|| eyre!("missing multiplier"))?;
                    ensure!(a != 0, "noncanonical zero");
                    terms.push((a, w));
                }
                Step::Row {
                    out: *out,
                    add,
                    linear: terms,
                    square: square.clone(),
                }
            }
            Shape::Call { args, outs } => {
                let rule = children.next().ok_or_else(|| eyre!("missing child"))?;
                let child = prior.get(rule).ok_or_else(|| eyre!("forward reference"))?;
                ensure!(child.arity as usize == args.len(), "call arity");
                Step::Call {
                    rule,
                    args: args.clone(),
                    outs: outs.clone(),
                }
            }
        });
    }
    ensure!(
        numbers.next().is_none() && children.next().is_none(),
        "unused parameter"
    );
    Ok(Rule {
        arity: t.arity,
        steps,
    })
}
fn check(table: &[Template], list: &[Instance], expected: &[Rule], jobs: u8) -> Result<()> {
    ensure!(
        (1..=2).contains(&jobs) && !table.is_empty() && list.len() == expected.len(),
        "packet size"
    );
    ensure!(
        table.iter().collect::<BTreeSet<_>>().len() == table.len(),
        "duplicate template"
    );
    let lane = |k| {
        table
            .iter()
            .skip(k)
            .step_by(jobs as usize)
            .try_for_each(universal)
    };
    if jobs == 1 {
        lane(0)?;
    } else {
        std::thread::scope(|s| -> Result<()> {
            let right = s.spawn(|| lane(1));
            let left = lane(0);
            right
                .join()
                .map_err(|_| eyre!("template worker failed"))??;
            left
        })?;
    }
    let mut used = 0;
    for (k, v) in list.iter().enumerate() {
        ensure!(v.0 <= used, "noncanonical template order");
        if v.0 == used {
            used += 1;
        }
        let t = table.get(v.0).ok_or_else(|| eyre!("unknown template"))?;
        let restored = bind(t, v, &expected[..k])?;
        ensure!(restored == expected[k], "ACIR mismatch at rule {k}");
    }
    ensure!(used == table.len(), "unused template");
    Ok(())
}
pub(super) fn encode(p: Proof, jobs: u8) -> Result<String> {
    let (templates, instances) = pack(&p.rules)?;
    check(&templates, &instances, &p.rules, jobs)?;
    Ok(serde_json::to_string(&Packet {
        version: p.version,
        templates,
        instances,
        programs: p.programs,
    })?)
}
#[cfg(test)]
mod tests;
