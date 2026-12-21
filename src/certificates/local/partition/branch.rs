//! A Boolean case split in the neighbourhood of one shared selector.
//! Every retained equation is a premise of the original circuit. Truncating
//! the traversal only weakens each leaf. Neither leaf supplies constants
//! or range bounds to the parent.
use super::*;
use std::collections::VecDeque;

const MAX_ROWS: usize = 256;

pub(in crate::certificates::local) fn check(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    bounds: &Bounds,
    known: &Known,
    selector: Witness,
    fuel: &mut usize,
) -> Option<Vec<Witness>> {
    charge(fuel, 1)?;
    if !known.wires.contains(&selector) || !bit(bounds, selector) {
        return None;
    }
    let mut queue = VecDeque::from([selector]);
    let mut seen = BTreeSet::from([selector]);
    let mut rows = BTreeSet::new();
    let mut prefix = Known::default();
    prefix.wires.insert(selector);
    'walk: while let Some(w) = queue.pop_front() {
        for &id in index.sites(signal_for(w)) {
            charge(fuel, 1)?;
            let Opcode::AssertZero(e) = &c.opcodes[id] else {
                continue;
            };
            if !rows.insert(id) {
                continue;
            }
            charge(
                fuel,
                1 + e.linear_combinations.len() + 2 * e.mul_terms.len(),
            )?;
            for v in e
                .linear_combinations
                .iter()
                .map(|t| t.1)
                .chain(e.mul_terms.iter().flat_map(|t| [t.1, t.2]))
            {
                if !seen.insert(v) {
                    continue;
                }
                if known.wires.contains(&v) {
                    prefix.wires.insert(v);
                } else {
                    queue.push_back(v);
                }
            }
            if rows.len() == MAX_ROWS {
                break 'walk;
            }
        }
    }
    let local = Circuit {
        opcodes: rows.into_iter().map(|id| c.opcodes[id].clone()).collect(),
        ..Default::default()
    };
    let mut run = |x| {
        let values = BTreeMap::from([(selector, x)]);
        leaf(&local, bounds, &prefix, values, true, fuel).map(|p| p.0)
    };
    let zero = run(F::zero())?;
    if zero.is_empty() {
        return None;
    }
    let one = run(F::one())?;
    let result: Vec<_> = zero.intersection(&one).copied().collect();
    (!result.is_empty()).then_some(result)
}

pub(in crate::certificates::local) fn find(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    bounds: &Bounds,
    known: &Known,
    fuel: &mut usize,
) -> Option<(u32, Vec<Witness>)> {
    charge(fuel, c.opcodes.len() + 1)?;
    let mut choices = BTreeMap::new();
    for op in &c.opcodes {
        let Opcode::AssertZero(e) = op else { continue };
        charge(fuel, e.mul_terms.len())?;
        for &(_, x, y) in &e.mul_terms {
            for (s, q) in [(x, y), (y, x)] {
                if known.wires.contains(&s) && !known.wires.contains(&q) && bit(bounds, s) {
                    *choices.entry(s).or_insert(0usize) += 1;
                }
            }
        }
    }
    let mut choices: Vec<_> = choices.into_iter().collect();
    choices.sort_by_key(|&(_, count)| std::cmp::Reverse(count));
    for (selector, _) in choices {
        if *fuel == 0 {
            break;
        }
        if let Some(wires) = check(c, index, bounds, known, selector, fuel) {
            return Some((selector.0, wires));
        }
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;
    use acir::circuit::opcodes::{BlackBoxFuncCall, FunctionInput};

    #[test]
    fn branch_budget_never_exports_a_single_leaf() {
        // y=b*x, z=b. On b=0 both y,z agree. On b=1 only z does.
        let mut y = Expression::default();
        y.push_multiplication_term(F::one(), Witness(0), Witness(1));
        y.push_addition_term(-F::one(), Witness(2));
        let mut z = Expression::default();
        z.push_addition_term(F::one(), Witness(0));
        z.push_addition_term(-F::one(), Witness(3));
        let c = Circuit {
            opcodes: vec![
                Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                    input: FunctionInput::Witness(Witness(0)),
                    num_bits: 1,
                }),
                Opcode::AssertZero(y),
                Opcode::AssertZero(z),
            ],
            ..Default::default()
        };
        let idx = OpcodeIndex::new(&c);
        let bounds = Bounds::new(&c);
        let known = Known {
            wires: BTreeSet::from([Witness(0)]),
            ..Default::default()
        };
        let run = |fuel: &mut usize| check(&c, &idx, &bounds, &known, Witness(0), fuel);
        let mut fuel = BUDGET;
        let expected = Some(vec![Witness(3)]);
        assert_eq!(run(&mut fuel), expected);
        let cost = BUDGET - fuel;
        for mut cutoff in 0..cost {
            assert_eq!(run(&mut cutoff), None);
        }
        let mut exact = cost;
        assert_eq!(run(&mut exact), expected);
        let mut ample = BUDGET;
        assert!(check(&c, &idx, &bounds, &Known::default(), Witness(0), &mut ample).is_none());
    }
}
