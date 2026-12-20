//! Untrusted elimination order. First propagate explicit definitions.
//! At a fixed point find an invertible minor in a remaining linear
//! component and use non-pivot columns as independent parameters.
use super::*;
use crate::translate::{OpcodeIndex, Worklist, signal_for};

type Row = BTreeMap<Witness, F>;

fn linear(e: &Expression<F>, pending: &BTreeSet<Witness>) -> Option<Row> {
    if e.mul_terms
        .iter()
        .any(|(_, x, y)| pending.contains(x) || pending.contains(y))
    {
        return None;
    }
    let mut row = Row::new();
    for &(k, w) in &e.linear_combinations {
        if pending.contains(&w) {
            add(&mut row, w, k);
        }
    }
    (!row.is_empty()).then_some(row)
}

fn consume(fuel: &mut usize, cost: usize) -> Result<()> {
    *fuel = fuel
        .checked_sub(cost)
        .ok_or_else(|| eyre!("equivalence planning budget exceeded"))?;
    Ok(())
}

fn minor(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    pending: &BTreeSet<Witness>,
    fuel: &mut usize,
) -> Result<Vec<Step>> {
    let mut basis = BTreeMap::<Witness, Row>::new();
    let mut rows = Vec::new();
    let mut variables = BTreeSet::new();
    // A row disjoint from the first row can become connected via a
    // later equation. Visit all incident rows before declaring a free
    // parameter, even when their opcode numbers precede the bridge.
    let mut seeds = 0..c.opcodes.len();
    let mut seen = BTreeSet::new();
    let mut frontier = BTreeSet::new();
    while let Some(id) = frontier
        .pop_first()
        .or_else(|| if rows.is_empty() { seeds.next() } else { None })
    {
        if !seen.insert(id) {
            continue;
        }
        let op = &c.opcodes[id];
        consume(fuel, 1)?;
        let Opcode::AssertZero(e) = op else { continue };
        consume(fuel, e.linear_combinations.len() + e.mul_terms.len())?;
        let Some(mut row) = linear(e, pending) else {
            continue;
        };
        if row.len() > BLOCK {
            continue;
        }
        for &w in row.keys() {
            if variables.insert(w) {
                let sites = index.sites(signal_for(w));
                consume(fuel, sites.len())?;
                frontier.extend(sites.iter().copied());
            }
        }
        while let Some((w, k)) = row.pop_first() {
            if let Some(pivot) = basis.get(&w) {
                consume(fuel, pivot.len() + 1)?;
                for (&v, &j) in pivot {
                    add(&mut row, v, -k * j);
                }
            } else {
                let inv = k.inverse();
                for j in row.values_mut() {
                    *j = *j * inv;
                }
                basis.insert(w, row);
                rows.push(id);
                break;
            }
        }
        if rows.len() == BLOCK {
            break;
        }
    }
    if rows.is_empty() {
        return Ok(vec![Step::Free(pending.first().unwrap().0)]);
    }
    let mut steps: Vec<_> = variables
        .iter()
        .filter(|w| !basis.contains_key(w))
        .map(|w| Step::Free(w.0))
        .collect();
    steps.push(Step::Solve {
        rows,
        wires: basis.keys().map(|w| w.0).collect(),
    });
    Ok(steps)
}

pub(super) fn build(c: &Circuit<F>) -> Result<Vec<Step>> {
    let inputs = c.circuit_arguments();
    let mut pending: BTreeSet<_> = circuit_witnesses(c).difference(&inputs).copied().collect();
    let index = OpcodeIndex::new(c);
    let mut work = Worklist::new(&index, c.opcodes.len());
    let mut steps = vec![];
    // Wires occurring only in hints have no ACIR constraints.
    pending.retain(|w| {
        if index.sites(signal_for(*w)).is_empty() {
            steps.push(Step::Free(w.0));
            false
        } else {
            true
        }
    });
    let mut fuel = 8_000_000;
    while !pending.is_empty() {
        let next = if let Some(id) = work.pop() {
            let Opcode::AssertZero(e) = &c.opcodes[id] else {
                continue;
            };
            consume(
                &mut fuel,
                1 + e.linear_combinations.len() + e.mul_terms.len(),
            )?;
            let Some(row) = linear(e, &pending) else {
                continue;
            };
            if row.len() != 1 {
                continue;
            }
            let w = row.first_key_value().unwrap().0;
            vec![Step::Solve {
                rows: vec![id],
                wires: vec![w.0],
            }]
        } else {
            minor(c, &index, &pending, &mut fuel)?
        };
        for step in next {
            let ids = match &step {
                Step::Free(w) => std::slice::from_ref(w),
                Step::Solve { wires, .. } => wires.as_slice(),
            };
            for &w in ids {
                ensure!(pending.remove(&Witness(w)), "repeated elimination");
                work.notify(signal_for(Witness(w)));
            }
            steps.push(step);
        }
    }
    Ok(steps)
}
