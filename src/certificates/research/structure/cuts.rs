//! T008-cuts for monomial labels. Exponent-wise max/min computes LCM/GCD.
use color_eyre::eyre::{Result, ensure};
use serde_json::{Value, json};
use std::collections::BTreeSet;

fn degree(row: &[u16]) -> u64 {
    row.iter().map(|&v| u64::from(v)).sum()
}
fn divides(a: &[u16], b: &[u16]) -> bool {
    a.iter().zip(b).all(|(u, v)| u <= v)
}
fn gcd(labels: &[Vec<u16>], group: u64) -> Vec<u16> {
    let mut g = vec![u16::MAX; labels[0].len()];
    for (i, label) in labels.iter().enumerate() {
        if group & (1 << i) != 0 {
            for (x, &y) in g.iter_mut().zip(label) {
                *x = (*x).min(y);
            }
        }
    }
    g
}
fn weight(a: &[u16], b: &[u16]) -> u64 {
    a.iter().zip(b).map(|(&u, &v)| u64::from(u.max(v))).sum()
}

pub(super) fn evaluate(labels: &[Vec<u16>], target: &[Vec<u16>]) -> Result<Value> {
    let n = labels.len();
    ensure!(
        (2..=32).contains(&n) && target.len() <= 256,
        "invalid tree size"
    );
    let width = labels[0].len();
    ensure!(
        (1..=32).contains(&width) && labels.iter().chain(target).all(|m| m.len() == width),
        "invalid monomial width"
    );
    ensure!(
        target.iter().collect::<BTreeSet<_>>().len() == target.len(),
        "repeated target term"
    );
    let all = (1u64 << n) - 1;
    let mut tree = Vec::new();
    let mut seen = 1u64;
    let mut total = 0;
    while seen != all {
        let (cost, u, v) = (0..n)
            .filter(|i| seen & (1 << i) != 0)
            .flat_map(|u| {
                (0..n)
                    .filter(|i| seen & (1 << i) == 0)
                    .map(move |v| (weight(&labels[u], &labels[v]), u, v))
            })
            .min()
            .unwrap();
        tree.push((u, v));
        total += cost;
        seen |= 1 << v;
    }
    let floor = labels.iter().map(|m| degree(m)).sum::<u64>() - degree(&gcd(labels, all));
    let compatible = total == floor;
    let owners: Vec<_> = target
        .iter()
        .map(|t| labels.iter().position(|g| divides(g, t)))
        .collect();
    let mut groups: Vec<u64> = (0..n).map(|i| 1 << i).collect();
    let mut cuts = Vec::new();
    let mut covered = vec![true; target.len()];
    for &(u, v) in tree.iter().rev() {
        let a = gcd(labels, groups[v]);
        let b = gcd(labels, all ^ groups[v]);
        for (ok, t) in covered.iter_mut().zip(target) {
            *ok &= divides(&a, t) || divides(&b, t);
        }
        cuts.push(json!({"edge":[u,v],"subtree":groups[v],"inside":a,"outside":b}));
        groups[u] |= groups[v];
    }
    if compatible {
        ensure!(
            covered
                .iter()
                .copied()
                .eq(owners.iter().map(Option::is_some)),
            "cut verification failed"
        );
    }
    Ok(
        json!({"compatible":compatible,"tree_weight":total,"lower_bound":floor,"cuts":cuts,"owners":owners,"cut_membership":covered}),
    )
}
