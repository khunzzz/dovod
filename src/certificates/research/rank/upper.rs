use super::linear::{Layer, dot};
use super::model::{Family, layer, sub};
use serde_json::{Value, json};

// Ordered coefficient from p2*(m3 e1 + m1 e3) + p3*m1 e2.
fn product(image: u32, j: u32) -> u32 {
    let (p2, p3) = ((image >> 3) & 1, (image >> 4) & 1);
    (p2 * ((j >> 2) & 1)) | ((p2 * (j & 1)) << 2) | ((p3 * (j & 1)) << 1)
}

pub(super) fn check(f: &Family) -> Result<(Value, usize), String> {
    let image = Layer::span(f.p.iter().map(|&(_, v)| f.pi(v)));
    if f.pi(1) != 1 || !image.equal(&Layer::span([1, 2, 4, 8, 16])) {
        return Err("wrong marked image".into());
    }
    let mut sources = Vec::new();
    for (c, &h) in f.h.iter().enumerate() {
        if f.pi(2 << h) != 8 || f.pi(4 << h) != 16 {
            return Err("unshared image".into());
        }
        for (k, &a) in f.b.iter().enumerate() {
            let (cost, s) = f.signal(c, k);
            let i = k as u32 + 1;
            if cost != a || (s & !7) != (8 | i) << h || !layer(&f.s, a).contains([s]) {
                return Err("unpaid signal or wrong sigma".into());
            }
            sources.push((i, a, f.pi(s)));
        }
    }
    let (mut paid_p, mut paid_s, mut mixed) = (0, 0, 0);
    for (k, &(i, a, v)) in sources.iter().enumerate() {
        if product(v, i) != v & 7 {
            return Err("diagonal correction mismatch".into());
        }
        let shift = sub(f.budget, a);
        for &h in &f.h {
            let paid = layer(&f.p, sub(f.p[h].0, shift));
            if ![1, 2, 4].iter().all(|&x| paid.contains([x])) {
                return Err("unpaid P correction".into());
            }
            paid_p += 1;
        }
        // Keep copies independent until after checking every reduced coefficient.
        for &(j, b, w) in &sources[..k] {
            let mut coefficient = product(v, j) ^ product(w, i);
            if i != j {
                let cross = (1..=7)
                    .find(|&x| dot(x, i) == 0 && dot(x, j) == 0)
                    .ok_or("missing intersection")?;
                let paid = layer(&f.s, sub(b, shift));
                if !paid.contains([cross]) {
                    return Err("unpaid S correction".into());
                }
                coefficient ^= cross;
                paid_s += 1;
            }
            if coefficient != 0 {
                return Err("mixed correction mismatch".into());
            }
            mixed += 1;
        }
    }
    Ok((
        json!({"image_rank":image.rank(),"linear_terms":sources.len(),"mixed_terms":mixed,
        "paid_s_pairs":paid_s,"paid_p_pairs":paid_p}),
        image.rank(),
    ))
}
