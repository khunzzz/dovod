//! Plan small triangular proofs without substituting or expanding the output.
//! Every selected lemma must still be constructed and replayed as an identity.
use super::Problem;
use std::collections::BTreeSet;

struct Rule {
    /// Witness slots in the initial (unpermuted) layout.
    support: BTreeSet<usize>,
    linear: BTreeSet<usize>,
}

pub(in crate::certificates) fn order(problem: &Problem) -> Vec<u32> {
    let s = &problem.statement;
    let mut known: BTreeSet<_> = (0..s.inputs).collect();
    let mut rules = Vec::new();
    for row in &problem.generators {
        let mut support = BTreeSet::new();
        let mut nonlinear = BTreeSet::new();
        for m in row.keys() {
            let degree = m.iter().copied().sum::<u16>();
            let vars = m
                .iter()
                .enumerate()
                .filter_map(|(i, &e)| (e != 0).then_some(i));
            support.extend(vars.clone());
            if degree > 1 {
                nonlinear.extend(vars);
            }
        }
        let linear = support.difference(&nonlinear).copied().collect();
        rules.push(Rule { support, linear });
    }
    // The first valid definition wins. A nonconstant coefficient of a wire
    // does not authorize division, even when all of its other inputs are known.
    let mut steps = Vec::new();
    loop {
        let before = known.len();
        for rule in &rules {
            let mut open = rule.support.difference(&known);
            let Some(&wire) = open.next() else { continue };
            if open.next().is_none() && rule.linear.contains(&wire) {
                steps.push((wire, &rule.support));
                known.insert(wire);
                if s.witnesses[wire] == s.witness {
                    let mut needed = BTreeSet::from([wire]);
                    let mut via = Vec::new();
                    for (w, deps) in steps.into_iter().rev() {
                        if needed.remove(&w) {
                            needed.extend(deps.iter().copied().filter(|&x| x != w));
                            if w != wire {
                                via.push(s.witnesses[w]);
                            }
                        }
                    }
                    via.reverse();
                    return via;
                }
            }
        }
        if known.len() == before {
            return Vec::new();
        }
    }
}
