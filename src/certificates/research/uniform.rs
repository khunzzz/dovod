//! P09 finite control. The integer rows are fixed once, before choosing the
//! characteristic. Unlike `grid`, no monomial is reduced modulo axis equations.
use super::prime::Span;
use color_eyre::eyre::{Result, eyre};
use serde_json::{Value, json};
use std::collections::BTreeMap;

type Powers = [u8; 7];
type Row = Vec<(i16, Powers)>;
const ONE: Powers = [0; 7];
fn letter(i: usize) -> Powers {
    let mut e = ONE;
    e[i] = 1;
    e
}
fn mul(x: Powers, y: Powers) -> Powers {
    std::array::from_fn(|i| x[i] + y[i])
}
fn degree(x: &Powers) -> u8 {
    x.iter().sum()
}

/// Indicator of one forbidden pattern on a triple of distinct Boolean axes.
fn indicator(triple: [usize; 3], bits: u8) -> Row {
    let mut row = vec![(1, ONE)];
    for (j, i) in triple.into_iter().enumerate() {
        let present = bits & (1 << j) != 0;
        let terms = row
            .iter()
            .map(|&(c, m)| (if present { c } else { -c }, mul(m, letter(i))))
            .collect::<Row>();
        if present {
            row = terms;
        } else {
            row.extend(terms);
        }
    }
    row
}
fn system() -> Vec<Row> {
    let mut rows = Vec::new();
    for triple in [[0, 1, 2], [0, 1, 3], [2, 3, 4]] {
        for bits in 0u8..8 {
            if bits.count_ones() != 1 {
                rows.push(indicator(triple, bits));
            }
        }
    }
    rows.push(vec![(1, letter(4))]);
    for i in 0..5 {
        let x = letter(i);
        rows.push(vec![(1, x), (-1, mul(x, x))]);
    }
    rows
}

fn monomials(variables: usize, limit: u8) -> Vec<Powers> {
    fn extend(start: usize, n: usize, remaining: u8, m: Powers, out: &mut Vec<Powers>) {
        out.push(m);
        if remaining > 0 {
            for i in start..n {
                extend(i, n, remaining - 1, mul(m, letter(i)), out);
            }
        }
    }
    let mut result = Vec::new();
    extend(0, variables, limit, ONE, &mut result);
    result
}

/// Compare ranks before/after adjoining the constant polynomial 1.
fn ranks(rows: &[Row], variables: usize, p: u16, d: u8) -> (usize, usize) {
    let monomials = monomials(variables, d);
    let indices: BTreeMap<_, _> = monomials.iter().enumerate().map(|(i, &m)| (m, i)).collect();
    let mut space = Span::new(p, indices.len());
    for row in rows {
        let terms: Vec<_> = row
            .iter()
            .map(|&(a, m)| (a.rem_euclid(p as i16) as u16, m))
            .filter(|&(a, _)| a != 0)
            .collect();
        let Some(price) = terms.iter().map(|(_, m)| degree(m)).max() else {
            continue;
        };
        for &shift in &monomials {
            if degree(&shift) + price > d {
                continue;
            }
            let mut v = vec![0; indices.len()];
            for &(c, m) in &terms {
                v[indices[&mul(m, shift)]] = c;
            }
            space.insert(v);
        }
    }
    let before = space.rank();
    let mut goal = vec![0; indices.len()];
    goal[indices[&ONE]] = 1;
    space.insert(goal);
    (before, space.rank())
}
fn levels(
    rows: &[Row],
    variables: usize,
    primes: &[u16],
    trace: &mut Vec<Value>,
) -> Result<Vec<u8>> {
    primes
        .iter()
        .map(|&prime| {
            for d in 1..=4 {
                let (rank, augmented) = ranks(rows, variables, prime, d);
                trace.push(json!({
                    "variables": variables, "prime": prime, "degree": d,
                    "rank": rank, "augmented": augmented,
                }));
                if rank == augmented {
                    return Ok(d);
                }
            }
            Err(eyre!("unit not represented within the control budget"))
        })
        .collect()
}

pub(super) fn evaluate() -> Result<Value> {
    let original = system();
    let mut extended = original.clone();
    extended.extend([
        vec![(6, letter(2))],
        vec![(4, letter(2)), (-4, ONE), (6, letter(5))],
        vec![(3, letter(0)), (-3, ONE), (6, letter(6))],
    ]);
    let primes = [2, 3, 5];
    let mut trace = Vec::new();
    let raw = levels(&original, 5, &primes, &mut trace)?;
    let adjusted = levels(&extended, 7, &primes, &mut trace)?;
    Ok(json!({
        "schema": "dovod-uniform-control-v1", "primes": primes,
        "raw": raw, "extended": adjusted, "trace": trace,
    }))
}
