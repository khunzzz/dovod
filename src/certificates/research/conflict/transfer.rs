//! T015 KERNEL §3: count admissible syzygies in a joint down-set.
use super::{Deserialize, Result, Value, ensure, json};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Profile {
    weight: Vec<u16>,
    budget: u32,
}
fn cost(w: &[u16], a: &[u64]) -> u64 {
    w.iter().zip(a).map(|(&x, y)| u64::from(x) * y).sum()
}

pub(super) fn count(sides: &[u16], growth: &[u16], profiles: &[Profile]) -> Result<Value> {
    let d = sides.len();
    ensure!(
        (1..=12).contains(&d) && growth.len() == d && !sides.contains(&0),
        "expected 1..12 positive sides and matching growth"
    );
    ensure!(
        (1..=32).contains(&profiles.len()) && profiles.iter().all(|p| p.weight.len() == d),
        "expected 1..32 matching profiles"
    );
    let h: Vec<_> = growth.iter().copied().map(u64::from).collect();
    let m: Vec<_> = sides
        .iter()
        .zip(&h)
        .map(|(&x, y)| u64::from(x) + y)
        .collect();
    let shifted: Vec<_> = profiles
        .iter()
        .map(|p| u64::from(p.budget) + cost(&p.weight, &h))
        .collect();
    let mut radices = Vec::new();
    let mut volume = 1u64;
    for j in 0..d {
        let cap = profiles
            .iter()
            .zip(&shifted)
            .filter(|(p, _)| p.weight[j] > 0)
            .map(|(p, b)| b / u64::from(p.weight[j]))
            .min()
            .ok_or_else(|| color_eyre::eyre::eyre!("unbounded coordinate"))?;
        volume *= cap + 1;
        ensure!(
            volume * d as u64 * profiles.len() as u64 <= 12_000_000,
            "transfer enumeration too large"
        );
        radices.push(cap + 1);
    }
    let mut histogram = vec![0u64; d + 1];
    let mut admissible = 0;
    let mut t = vec![0; d];
    let mut witness = None;
    for mut idx in 0..volume {
        for (x, r) in t.iter_mut().zip(&radices) {
            *x = idx % r;
            idx /= r;
        }
        if profiles
            .iter()
            .zip(&shifted)
            .any(|(p, b)| cost(&p.weight, &t) > *b)
        {
            continue;
        }
        admissible += 1;
        if t.iter().zip(&h).any(|(x, y)| x < y) {
            let count = t.iter().zip(&m).filter(|(x, y)| x >= y).count();
            histogram[count] += 1;
            if count >= 2 && witness.is_none() {
                let pair: Vec<_> = (0..d).filter(|&i| t[i] >= m[i]).take(2).collect();
                let mut a = t.clone();
                for &i in &pair {
                    a[i] -= m[i];
                }
                witness = Some(json!({"pair":pair,"exponent":a,"price_exponent":t}));
            }
        }
    }
    let k: u64 = histogram
        .iter()
        .enumerate()
        .map(|(j, n)| j.saturating_sub(1) as u64 * n)
        .sum();
    Ok(json!({
        "kind": "transfer",
        "shifted": shifted,
        "large_sides": m,
        "admissible": admissible,
        "deficient_by_axes": histogram,
        "kernel_dimension": k,
        "first_relation": witness
    }))
}
