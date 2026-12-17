//! V14 alternative to the trace argument: keep z,y independent.
use super::linear::{Basis, Layer, bits};
use super::model::{Family, ZERO, layer, le, q, sub};
use serde_json::{Value, json};
use std::collections::{BTreeMap, BTreeSet};

// Up to eleven letters (seven z, four y). Diagonal slots encode z^2 = z.
type Column = [u32; 66];
fn product(form: u32, shift: Option<usize>, v: u32) -> Column {
    let mut out = [0; 66];
    for i in bits(form) {
        let j = shift.unwrap_or(i);
        let k = i.max(j);
        out[k * (k + 1) / 2 + i.min(j)] ^= v;
    }
    out
}

// One witness for each possible nonzero kernel vector on C except the mark.
fn cheap_rows(f: &Family) -> Result<usize, String> {
    let x = f.p[1].0;
    let w = f.p[f.h[0]].0;
    let min_shift =
        f.p.iter()
            .chain(&f.s)
            .map(|(a, _)| f.budget[1] - a[1])
            .min()
            .ok_or("empty prices")?;
    if !layer(&f.p, x).equal(&Layer::span([1, 2, 4]))
        || !le(x, w)
        || f.b.iter().any(|&b| !le(w, b))
        || min_shift <= x[1]
        || 2 * min_shift <= w[1]
        || f.b.iter().any(|b| 2 * min_shift <= b[1])
    {
        return Err("bad external reserves".into());
    }
    let mut killed = 0;
    for kernel in 2..=7 {
        let b = kernel ^ 1;
        let a = f.p[b as usize + 2].0;
        let t = layer(&f.s, a);
        if !le(x, a) || min_shift <= a[1] || !t.contains([b]) || t.contains([1]) {
            return Err("single-link obstruction failed".into());
        }
        killed += 1;
    }
    // Both u substitutions must force the same constant coefficient in P_X.
    for r in [2, 4] {
        let valid: Vec<_> = (0..8)
            .filter(|&p| {
                (0..=1).all(|eps| {
                    let a = f.p[(r ^ eps) as usize + 2].0;
                    layer(&f.s, a).contains([p ^ eps])
                })
            })
            .collect();
        if valid != [r] {
            return Err("cheap constant not forced".into());
        }
    }
    Ok(killed)
}

fn trial(f: &Family, forms: &[u32]) -> Result<(usize, bool, usize), String> {
    let kernel = Layer::span(forms.iter().copied()).annihilator(4)?;
    let w = f.p[f.h[0]].0;
    let mut prices = Vec::new();
    let mut blocks = Vec::new();
    let mut m = [0; 4];
    let mut target = [0; 66];
    for (k, &a) in f.b.iter().enumerate() {
        let i = k as u32 + 1;
        let z = 1 << k;
        prices.push(sub(f.budget, a));
        blocks.push((&f.s, a, z));
        for r in bits(8 | i) {
            m[r] |= z;
        }
        let signal = f.signal(0, k).1;
        if signal != ((8 | i) << f.h[0]) ^ q(i) || !layer(&f.s, a).contains([signal]) {
            return Err("compressed signal missing".into());
        }
        target[k * (k + 1) / 2 + k] = q(i);
    }
    let mut span = Basis::new();
    let mut columns = 0;
    for &v in &kernel {
        let y = 1 << prices.len();
        prices.push(sub(f.budget, w));
        for r in bits(v) {
            m[r] |= y;
        }
        // Relax Lw to arbitrary C coefficients at each y simultaneously.
        for c in [1, 2, 4] {
            span.insert(product(y, None, c));
            columns += 1;
        }
    }
    for (r, form) in m.iter().enumerate() {
        blocks.push((&f.p, w, *form));
        if !layer(&f.p, w).contains([1 << (f.h[0] + r)]) {
            return Err("unpaid h".into());
        }
    }
    for (k, v) in (9..=15).chain(kernel).enumerate() {
        let recovered = m
            .iter()
            .enumerate()
            .fold(0, |a, (r, x)| a | (((x >> k) & 1) << r));
        if recovered != v {
            return Err("M or kernel column lost".into());
        }
    }
    // All paid generators, no shifts and all permitted singleton shifts.
    for (rows, a, form) in blocks {
        for (shift, p) in std::iter::once((None, ZERO))
            .chain(prices.iter().enumerate().map(|(k, &p)| (Some(k), p)))
        {
            let residual = sub(a, p);
            for &(cost, v) in rows {
                if le(cost, residual) {
                    span.insert(product(form, shift, v));
                    columns += 1;
                }
            }
        }
    }
    Ok((span.rank(), span.contains(target), columns))
}

pub(super) fn check(f: &Family) -> Result<Value, String> {
    let killed = cheap_rows(f)?;
    let mut planes = BTreeSet::new();
    for a in 1..16 {
        for b in 1..a {
            let mut plane = vec![a, b, a ^ b];
            plane.sort_unstable();
            planes.insert(plane);
        }
    }
    if planes.len() != 35 {
        return Err("incomplete plane set".into());
    }
    let mut systems = Vec::new();
    for (codim, cases) in [
        vec![vec![]],
        (1..16).map(|a| vec![a]).collect(),
        planes.into_iter().collect(),
    ]
    .iter()
    .enumerate()
    {
        let mut hist = BTreeMap::new();
        let (mut compatible, mut total) = (0, 0);
        for forms in cases {
            let (rank, inside, columns) = trial(f, forms)?;
            *hist.entry((rank, inside)).or_insert(0usize) += 1;
            total += columns;
            compatible += usize::from(inside);
            if codim < 2 && inside {
                return Err("low-rank obstruction failed".into());
            }
            if forms == &[2, 4, 6] && !inside {
                return Err("upper map fails necessary condition".into());
            }
        }
        let histogram: Vec<_> = hist
            .into_iter()
            .map(|((r, ok), count)| (r, ok, count))
            .collect();
        systems.push(
            json!({"codimension":codim,"cases":cases.len(),"compatible":compatible,
            "columns":total,"histogram":histogram}),
        );
    }
    Ok(json!({"killed_c_directions":killed,"systems":systems,"test":"necessary_only"}))
}
