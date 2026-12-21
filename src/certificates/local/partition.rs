//! Replay an exhaustive partition by shared Boolean witnesses. Only equality
//! facts in the intersection of ALL leaves may escape the partition.
use super::{
    AcirField, BTreeMap, BTreeSet, Circuit, F, Known, Opcode, OpcodeIndex, Witness, Worklist,
    division::Bounds, indicator::Indicators, local_width, pair, residual, signal_for,
};
use acir::native_types::Expression;
use num_traits::One;

pub(super) mod branch;
mod quotient;

pub(super) const BUDGET: usize = 2_000_000;
const LIMIT: usize = 4;

fn charge(fuel: &mut usize, amount: usize) -> Option<()> {
    if *fuel < amount {
        *fuel = 0;
        return None;
    }
    *fuel -= amount;
    Some(())
}

fn bit(bounds: &Bounds, w: Witness) -> bool {
    bounds.upper(w).is_some_and(|n| n.is_one())
}

pub(crate) fn partition_consequences(
    c: &Circuit<F>,
    index: &OpcodeIndex,
    determined: &BTreeSet<usize>,
    fuel: &mut usize,
    local_fuel: &mut usize,
) -> Vec<Witness> {
    if c.opcodes.len() > 300_000
        || c.opcodes
            .iter()
            .any(|op| matches!(op, Opcode::AssertZero(e) if !local_width(e)))
    {
        *fuel = 0;
        *local_fuel = 0;
        return vec![];
    }
    let known = Known {
        wires: determined
            .iter()
            .filter_map(|s| {
                s.checked_sub(1)
                    .and_then(|i| u32::try_from(i).ok())
                    .map(Witness)
            })
            .collect(),
        ..Default::default()
    };
    let bounds = Bounds::new(c);
    if let Some((_, wires)) = find(c, &bounds, &known, fuel) {
        return wires;
    }
    branch::find(c, index, &bounds, &known, local_fuel).map_or_else(Vec::new, |(_, w)| w)
}

pub(super) fn find(
    c: &Circuit<F>,
    bounds: &Bounds,
    known: &Known,
    fuel: &mut usize,
) -> Option<(Vec<u32>, Vec<Witness>)> {
    charge(fuel, c.opcodes.len() + 1)?;
    let mut bits = BTreeSet::new();
    let mut division = false;
    for op in &c.opcodes {
        let Opcode::AssertZero(e) = op else { continue };
        for &(_, x, y) in &e.mul_terms {
            for (d, q) in [(x, y), (y, x)] {
                if known.wires.contains(&d) && bit(bounds, d) {
                    bits.insert(d);
                }
                if !known.wires.contains(&q)
                    && bounds.upper(q).is_some()
                    && e.linear_combinations.iter().any(|&(_, w)| {
                        w != q && !known.wires.contains(&w) && bounds.upper(w).is_some()
                    })
                {
                    division = true;
                }
            }
        }
    }
    if division && let Some(wires) = check(c, bounds, known, &[], fuel) {
        return Some((vec![], wires));
    }
    let inputs = c.circuit_arguments();
    let mut choices: Vec<_> = bits.into_iter().collect();
    choices.sort_by_key(|w| !inputs.contains(w));
    // Keep independent groups cheap. A failed search is inconclusive.
    choices.truncate(16);
    for group in choices.chunks(LIMIT) {
        let mut selectors: Vec<_> = group.iter().map(|w| w.0).collect();
        selectors.sort_unstable();
        if let Some(wires) = check(c, bounds, known, &selectors, fuel) {
            return Some((selectors, wires));
        }
    }
    None
}

// Collect like terms AFTER substitution. Unassigned products, including
// squares and terms depending on free hints, stay in the equation.
fn specialize(e: &Expression<F>, values: &mut BTreeMap<Witness, F>) -> Expression<F> {
    let mut constant = e.q_c;
    let mut linear = BTreeMap::new();
    let mut products = BTreeMap::new();
    let mut changed = false;
    for &(k, w) in &e.linear_combinations {
        if let Some(&v) = values.get(&w) {
            changed = true;
            constant += k * v;
        } else {
            *linear.entry(w).or_insert(F::zero()) += k;
        }
    }
    for &(k, x, y) in &e.mul_terms {
        match (values.get(&x), values.get(&y)) {
            (None, None) => {
                *products.entry(pair(x, y)).or_insert(F::zero()) += k;
                continue;
            }
            (Some(&a), Some(&b)) => constant += k * a * b,
            (Some(&a), None) => *linear.entry(y).or_insert(F::zero()) += k * a,
            (None, Some(&b)) => *linear.entry(x).or_insert(F::zero()) += k * b,
        }
        changed = true;
    }
    let row = Expression {
        q_c: constant,
        mul_terms: products
            .into_iter()
            .filter(|(_, k)| !k.is_zero())
            .map(|((x, y), k)| (k, x, y))
            .collect(),
        linear_combinations: linear
            .into_iter()
            .filter(|(_, k)| !k.is_zero())
            .map(|(x, k)| (k, x))
            .collect(),
    };
    if changed
        && row.mul_terms.is_empty()
        && let &[(k, w)] = row.linear_combinations.as_slice()
    {
        values.insert(w, -constant * k.inverse());
    }
    row
}

fn leaf(
    c: &Circuit<F>,
    bounds: &Bounds,
    prefix: &Known,
    mut values: BTreeMap<Witness, F>,
    narrow: bool,
    fuel: &mut usize,
) -> Option<(BTreeSet<Witness>, bool)> {
    charge(fuel, c.opcodes.len() + prefix.wires.len() + 1)?;
    let mut branch = Circuit::default();
    for op in &c.opcodes {
        if let Opcode::AssertZero(e) = op {
            charge(fuel, e.linear_combinations.len() + e.mul_terms.len() + 1)?;
            branch
                .opcodes
                .push(Opcode::AssertZero(specialize(e, &mut values)));
        }
    }
    let local = narrow.then(|| bounds.restricted(&branch));
    let bounds = local.as_ref().unwrap_or(bounds);
    let index = OpcodeIndex::new(&branch);
    let divisions = quotient::Rules::new(&branch, &index, bounds);
    let indicators = Indicators::new(&branch);
    let mut known = Known {
        wires: prefix.wires.clone(),
        ..Default::default()
    };
    known.wires.extend(values.keys());
    let mut work = Worklist::new(&index, branch.opcodes.len());
    let mut used = false;
    while let Some(id) = work.pop() {
        let Opcode::AssertZero(e) = &branch.opcodes[id] else {
            unreachable!()
        };
        charge(fuel, 1 + e.linear_combinations.len() + e.mul_terms.len())?;
        let mut wake = indicators.apply(id, &mut known).unwrap_or_default();
        if let Some(terms) = residual(&branch, id, &known) {
            match *terms.as_slice() {
                [(w, _)] => wake.push(w),
                [x, y] if bounds.proves(x, y) => wake.extend([x.0, y.0]),
                _ => {}
            }
        } else if let Some((q, r)) = divisions.prove(e, &known, fuel)? {
            wake.extend([q, r]);
            used = true;
        } else if let &[(_, x, y)] = e.mul_terms.as_slice()
            && e.linear_combinations.is_empty()
            && !e.q_c.is_zero()
        {
            // k*x*y = nonzero. Either fixed factor pins the other.
            for (a, b) in [(x, y), (y, x)] {
                if known.wires.contains(&a) && !known.wires.contains(&b) {
                    wake.push(b);
                }
            }
        }
        for w in wake {
            known.wires.insert(w);
            work.notify(signal_for(w));
        }
    }
    known.wires.retain(|w| !prefix.wires.contains(w));
    Some((known.wires, used))
}

pub(super) fn check(
    c: &Circuit<F>,
    bounds: &Bounds,
    known: &Known,
    selectors: &[u32],
    fuel: &mut usize,
) -> Option<Vec<Witness>> {
    if selectors.len() > LIMIT
        || selectors.windows(2).any(|s| s[0] >= s[1])
        || selectors
            .iter()
            .map(|&i| Witness(i))
            .any(|w| !known.wires.contains(&w) || !bit(bounds, w))
    {
        return None;
    }
    let mut common: Option<BTreeSet<Witness>> = None;
    for mask in 0..1usize << selectors.len() {
        let values = selectors
            .iter()
            .enumerate()
            .map(|(i, &w)| (Witness(w), F::from(((mask >> i) & 1) as u128)))
            .collect();
        let (wires, used) = leaf(c, bounds, known, values, false, fuel)?;
        if selectors.is_empty() && !used {
            return None;
        }
        let intersection = match common {
            None => wires,
            Some(mut prev) => {
                prev.retain(|w| wires.contains(w));
                prev
            }
        };
        if intersection.is_empty() {
            return None;
        }
        common = Some(intersection);
    }
    Some(common?.into_iter().collect())
}
