//! P02/P08/P12R: bounded one-row filtration, not an asymptotic theorem.
//! Multiplication in the full prime grid uses X^p = X *after* charging G·m.
use super::prime::Span;
use color_eyre::eyre::{Result, ensure};
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use std::collections::BTreeSet;

type Exponent = [u8; 3];
type Terms = Vec<(u16, Exponent)>;
type Weights = [u32; 3];
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    prime: u8,
    goal: Terms,
    generator: Terms,
    weights: Vec<Weights>,
}

fn price(m: Exponent, w: Weights) -> u64 {
    m.into_iter()
        .zip(w)
        .map(|(e, k)| u64::from(e) * u64::from(k))
        .sum()
}
fn degree(row: &Terms, w: Weights) -> u64 {
    row.iter().map(|&(_, m)| price(m, w)).max().unwrap_or(0)
}
fn check(row: &Terms, p: u8) -> Result<()> {
    let mut seen = BTreeSet::new();
    ensure!(!row.is_empty(), "expected nonempty reduced polynomial");
    for &(c, m) in row {
        ensure!(
            c > 0 && c < u16::from(p) && m.iter().all(|&e| e < p) && seen.insert(m),
            "expected distinct reduced monomials and nonzero residues"
        );
    }
    Ok(())
}

fn index(m: Exponent, p: u8) -> usize {
    m.into_iter()
        .fold(0, |i, e| i * usize::from(p) + usize::from(e))
}
fn column(row: &Terms, m: Exponent, p: u8) -> Vec<u16> {
    let mut v = vec![0; usize::from(p).pow(3)];
    for &(coefficient, a) in row {
        let key = std::array::from_fn(|i| {
            let e = a[i] + m[i];
            if e >= p { e - (p - 1) } else { e }
        });
        let x = &mut v[index(key, p)];
        *x = (*x + coefficient) % u16::from(p);
    }
    v
}

/// A row mask records all the profiles violated by one multiplier monomial.
/// Preserve the entire allowed set, not merely the answer for this goal.
fn compress(masks: &[u32], n: usize) -> Vec<usize> {
    let mut keep = (1u32 << n) - 1;
    for j in (0..n).rev() {
        let next = keep & !(1 << j);
        if masks.iter().all(|&m| m == 0 || m & next != 0) {
            keep = next;
        }
    }
    (0..n).filter(|&j| keep & (1 << j) != 0).collect()
}
#[derive(Serialize)]
struct Measurement {
    rank: usize,
    augmented: usize,
    attainable: bool,
}

fn measure(mut span: Span, goal: &[u16]) -> Measurement {
    let rank = span.rank();
    let attainable = !span.insert(goal.to_vec());
    Measurement {
        rank,
        augmented: span.rank(),
        attainable,
    }
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    let Request {
        prime: p,
        goal,
        generator,
        weights,
    } = serde_json::from_slice(bytes)?;
    ensure!(matches!(p, 2 | 3 | 5 | 7), "prime must be 2, 3, 5 or 7");
    check(&goal, p)?;
    check(&generator, p)?;
    ensure!(
        (1..=16).contains(&weights.len()) && weights.iter().flatten().all(|&w| w > 0),
        "expected 1..16 positive weight triples"
    );
    let budgets: Vec<_> = weights.iter().map(|&w| degree(&goal, w)).collect();
    ensure!(
        goal.iter().any(|&(_, m)| weights
            .iter()
            .zip(&budgets)
            .all(|(&w, &d)| price(m, w) == d)),
        "goal must have a common maximal term"
    );
    let costs: Vec<_> = weights.iter().map(|&w| degree(&generator, w)).collect();
    let target = column(&goal, [0; 3], p);
    let mut all = Span::new(u16::from(p), target.len());
    let mut common = all.clone();
    let mut private = vec![Vec::new(); weights.len()];
    let mut masks = Vec::new();
    for x in 0..p {
        for y in 0..p {
            for z in 0..p {
                let m = [x, y, z];
                let v = column(&generator, m, p);
                all.insert(v.clone());
                let mut mask = 0u32;
                for (j, &w) in weights.iter().enumerate() {
                    if costs[j] + price(m, w) > budgets[j] {
                        mask |= 1 << j;
                    }
                }
                masks.push(mask);
                match mask.count_ones() {
                    0 => {
                        common.insert(v);
                    }
                    1 => private[mask.trailing_zeros() as usize].push(v),
                    _ => {}
                }
            }
        }
    }
    // Evaluation is an isomorphism on reduced polynomials. Multiplication by
    // G has rank |supp G| in the point basis, so this checks both premises.
    ensure!(all.rank() < target.len(), "generator must vanish somewhere");
    ensure!(
        !all.insert(target.clone()),
        "goal must vanish wherever the generator vanishes"
    );
    let without: Vec<_> = private
        .into_iter()
        .map(|added| {
            let mut span = common.clone();
            for v in added {
                span.insert(v);
            }
            measure(span, &target)
        })
        .collect();
    let full = measure(common, &target);
    let minimal = !full.attainable && without.iter().all(|s| s.attainable);
    Ok(json!({
        "schema": "dovod-grid-v1", "prime": p, "budgets": budgets,
        "filter_indices": compress(&masks,weights.len()),
        "full": full, "without": without, "minimal_conflict": minimal,
    }))
}
