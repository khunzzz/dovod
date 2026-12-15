#[cfg(test)]
mod tests;
use std::collections::{BTreeMap, BTreeSet};
const TABLE: &str = include_str!("../units.csv");
type Pair = (u128, u128);
type Result19<T> = Result<T, &'static str>;
fn collect(rows: &[&str]) -> Result19<(Vec<Pair>, Vec<Pair>)> {
    if rows.len() != 109
        || rows[0]
            != "id,sha256_acir,class,static_main,representation,selected_pair,normal_form,sha256_source"
    {
        return Err("scope");
    }
    let mut prev = "";
    let mut a: BTreeMap<&str, Pair> = BTreeMap::new();
    let mut b: BTreeMap<&str, Pair> = BTreeMap::new();
    let mut wires = BTreeMap::new();
    let mut aliases = BTreeMap::new();
    let mut represented = BTreeSet::new();
    let mut all = BTreeSet::new();
    for line in &rows[1..] {
        let [id, h, code, out, _, mark, key, src]: [&str; 8] = line
            .split(',')
            .collect::<Vec<_>>()
            .try_into()
            .map_err(|_| "row")?;
        if id <= prev
            || h.len() != 64
            || src.len() != 64
            || !matches!(out, "unknown" | "verified")
            || !matches!(mark, "0" | "1")
        {
            return Err("schema");
        }
        prev = id;
        if *aliases.entry(code).or_insert(key) != key {
            return Err("class label");
        }
        let p = (u128::from(out == "unknown"), u128::from(out == "verified"));
        let v = a.entry(key).or_default();
        v.0 += p.0;
        v.1 += p.1;
        if let Some(old) = wires.insert(h, (key, out)) {
            if old != (key, out) {
                return Err("bytecode conflict");
            }
        } else {
            let v = b.entry(key).or_default();
            v.0 += p.0;
            v.1 += p.1;
        }
        all.insert((key, out));
        if mark == "1" && !represented.insert((key, out)) {
            return Err("repeat");
        }
    }
    if represented != all
        || aliases.len() != a.len()
        || wires.len() != 102
        || a.len() != 72
        || a.keys().ne(b.keys())
    {
        return Err("missing row");
    }
    Ok((a.into_values().collect(), b.into_values().collect()))
}
// Balanced integer convolution, with separate checks of mass and first moment.
fn values(data: &[Pair]) -> Result19<Vec<u128>> {
    if data.is_empty() || data.contains(&(0, 0)) {
        return Err("empty");
    }
    fn poly(data: &[Pair]) -> Vec<u128> {
        if data.len() == 1 {
            return vec![data[0].0, data[0].1];
        }
        let (a, b) = data.split_at(data.len() / 2);
        let l = poly(a);
        let r = poly(b);
        let mut out = vec![0; data.len() + 1];
        for (i, x) in l.iter().enumerate() {
            for (j, y) in r.iter().enumerate() {
                out[i + j] += x * y;
            }
        }
        out
    }
    let z = poly(data);
    let t = data.iter().map(|(u, v)| u + v).product::<u128>();
    let first = data.iter().map(|(u, v)| t / (u + v) * v).sum::<u128>();
    if z.iter().sum::<u128>() != t
        || z.iter()
            .enumerate()
            .map(|(i, x)| i as u128 * x)
            .sum::<u128>()
            != first
    {
        return Err("moment");
    }
    Ok(z)
}
fn main() -> Result19<()> {
    if std::env::args_os().len() != 1 {
        return Err("fixed data only");
    }
    let (a, b) = collect(&TABLE.lines().collect::<Vec<_>>())?;
    let (s, w) = std::thread::scope(|scope| {
        let l = scope.spawn(|| values(&a));
        let r = scope.spawn(|| values(&b));
        (l.join(), r.join())
    });
    let left = s.map_err(|_| "sources")??;
    let right = w.map_err(|_| "bytes")??;
    println!("n_verified,ways_acir,ways_source");
    for (i, (x, y)) in right.iter().zip(left).enumerate() {
        println!("{i},{x},{y}");
    }
    Ok(())
}
