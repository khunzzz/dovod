//! Replay an explicit combination whose residual is an injective packing.
//! All interval bounds concern individual ACIR solutions. Differences may
//! have either sign and need no assumption about the Brillig hint.
use super::super::division::Bounds;
use super::*;
use num_bigint::BigUint;
use num_traits::Zero;

fn gcd(mut a: BigUint, mut b: BigUint) -> BigUint {
    while !b.is_zero() {
        let r = a % &b;
        a = b;
        b = r;
    }
    a
}

// Suppose sum(a_i * delta_i) vanishes in the field. Its integer lift
// is divisible by both p and the overall gcd. Once this lift must be
// zero, separate the last term from the preceding terms, recursively.
fn separated(mut digits: Vec<(BigUint, &BigUint)>, p: &BigUint) -> bool {
    digits.sort_unstable_by(|a, b| a.0.cmp(&b.0));
    let mut width = BigUint::zero();
    let mut divisor = BigUint::zero();
    for (weight, bound) in digits {
        let span = &weight * bound;
        let next = gcd(divisor.clone(), weight.clone());
        // A nonzero value on either side would be a common multiple.
        if width >= weight && !span.is_zero() {
            let lcm = (&divisor / &next) * weight;
            if width >= lcm && span >= lcm {
                return false;
            }
        }
        width += span;
        divisor = next;
    }
    width < p * divisor
}

fn unpack(sum: &Terms, bounds: &Bounds) -> Option<Vec<Witness>> {
    if !(2..=MAX_COLUMNS).contains(&sum.len()) {
        return None;
    }
    let p = field_modulus();
    let mut wires = Vec::new();
    let mut digits = Vec::new();
    for (&key, &k) in sum {
        let Column::Wire(w) = key else { return None };
        let a = to_biguint(k);
        let b = &p - &a;
        digits.push((a.min(b), bounds.upper(w)?));
        wires.push(w);
    }
    separated(digits, &p).then_some(wires)
}

pub(in crate::certificates::local) fn check(
    c: &Circuit<F>,
    known: &Known,
    bounds: &Bounds,
    sources: &[(usize, String)],
    trace: Option<&Trace>,
) -> Result<Vec<Witness>> {
    let sum = reconstruct(c, known, sources)?;
    let wires =
        unpack(&sum, bounds).ok_or_else(|| color_eyre::eyre::eyre!("unproved digit separation"))?;
    if let Some(t) = trace {
        for (id, _) in sources {
            math::equation(t, c, *id);
        }
        t.log(
            4,
            "digits",
            format_args!(
                "{} rows, separated digits => equal {wires:?}",
                sources.len()
            ),
        );
    }
    Ok(wires)
}

// Eliminate temporary sums without a range. Keep all bounded columns so
// the checker can see the complete weighted representation, even if Noir
// split it over several AssertZero instructions.
pub(in crate::certificates::local) fn find(
    c: &Circuit<F>,
    known: &Known,
    bounds: &Bounds,
    fuel: &mut usize,
) -> Vec<(Vec<Witness>, Step)> {
    let mut basis = BTreeMap::new();
    let mut reserved = BTreeSet::new();
    let mut out = vec![];
    'rows: for (id, op) in c.opcodes.iter().enumerate() {
        let Opcode::AssertZero(e) = op else { continue };
        *fuel = fuel.saturating_sub(1 + e.mul_terms.len() + e.linear_combinations.len());
        if *fuel == 0 {
            break;
        }
        let mut row = Row {
            terms: Terms::new(),
            sources: BTreeMap::from([(id, F::one())]),
        };
        accumulate(&mut row.terms, e, known, F::one());
        loop {
            *fuel = fuel.saturating_sub(1 + row.terms.len());
            if *fuel == 0 {
                break 'rows;
            }
            let key = row
                .terms
                .keys()
                .rev()
                .find(|key| match key {
                    Column::Product(..) => true,
                    Column::Wire(w) => bounds.upper(*w).is_none(),
                })
                .copied();
            let Some(key) = key else { break };
            let k = row.terms.remove(&key).unwrap();
            if let Some(pivot) = basis.get(&key) {
                if row.subtract(k, pivot, fuel).is_none() {
                    continue 'rows;
                }
            } else {
                // A full basis cannot admit another pivot, but later rows
                // may need no elimination or only pivots already stored.
                // Discard the whole row if a free column cannot be removed.
                if basis.len() < MAX_PIVOTS {
                    row.normalize(k);
                    basis.insert(key, row);
                }
                continue 'rows;
            }
        }
        if row.terms.len() < 2 {
            continue;
        }
        let mut wires = unpack(&row.terms, bounds);
        if wires.is_none() {
            // The common field scale need not be a small integer.
            let k = *row.terms.first_key_value().unwrap().1;
            if k != F::one() && k != -F::one() {
                row.normalize(k);
                wires = unpack(&row.terms, bounds);
            }
        }
        if let Some(wires) = wires
            && wires.iter().all(|w| !reserved.contains(w))
        {
            reserved.extend(wires.iter().copied());
            out.push((
                wires,
                Step::Digits {
                    digits: row.weights(),
                },
            ));
        }
    }
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn digit_separation_agrees_with_two_digit_boxes_and_checks_wrap() {
        for a in 1u32..=12 {
            for b in 1u32..=12 {
                for u in 1u32..=7 {
                    for v in 1u32..=7 {
                        let sums: BTreeSet<_> = (0..=u)
                            .flat_map(|x| (0..=v).map(move |y| a * x + b * y))
                            .collect();
                        let unique = sums.len() == ((u + 1) * (v + 1)) as usize;
                        assert_eq!(
                            separated(
                                vec![(a.into(), &u.into()), (b.into(), &v.into())],
                                &field_modulus()
                            ),
                            unique
                        );
                    }
                }
            }
        }
        // A packing with width exactly p can represent 0 twice.
        let p = field_modulus();
        let half = (&p - 1u32) >> 1usize;
        assert!(!separated(
            vec![(1u32.into(), &1u32.into()), (half.clone(), &2u32.into())],
            &p
        ));
        // Width may exceed p if every difference is an even integer.
        assert!(separated(
            vec![(2u32.into(), &1u32.into()), (half.clone(), &2u32.into())],
            &p
        ));
    }
}
