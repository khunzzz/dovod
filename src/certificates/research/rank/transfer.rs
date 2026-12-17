use super::linear::{Basis, Layer, bits};
use super::model::{Family, ZERO, grid, layer, sub};
use serde_json::{Value, json};

// One word per input coordinate of E; last word is the affine RHS.
fn equation(x: u32, u: u32, rhs: u32) -> [u32; 33] {
    let mut row = [0; 33];
    for k in bits(x) {
        row[k] = u;
    }
    row[32] = rhs;
    row
}

pub(super) fn check(f: &Family) -> Result<(Value, Value, usize), String> {
    let dim = f.p.len();
    let mut system = Basis::new();
    for j in 0..dim {
        system.insert(equation(1, 1 << j, u32::from(j == 0)));
    }
    let mut constraints = dim;
    let (p, s) = (grid(&f.p), grid(&f.s));
    let mut top = ZERO;
    for (grid, rows) in [(&p, &f.p), (&s, &f.s)] {
        for &a in grid {
            if layer(rows, a).rows().any(|v| f.pi(v) != 0) {
                top = std::array::from_fn(|j| top[j].max(a[j]));
            }
        }
    }
    let star = sub(f.budget, top);
    if star.iter().any(|&p| p <= 0) || 2 * star[1] <= top[1] {
        return Err("two-letter shift not excluded".into());
    }
    let mut immobile = Layer::span([1]);
    let mut fixed_nodes = 0;
    for (grid, rows, split) in [(&p, &f.p, &f.p), (&s, &f.s, &f.split)] {
        for &a in grid {
            let t = layer(rows, a);
            if !t.equal(&layer(split, a)) {
                return Err("layer decomposition mismatch".into());
            }
            let fixed = layer(rows, sub(a, star)).rank() == 0;
            if fixed && t.rank() > 0 {
                fixed_nodes += 1;
            }
            let dual = t.annihilator(dim)?;
            for x in t.rows() {
                if fixed {
                    immobile.insert([f.pi(x)]);
                }
                if !t.contains([x & f.keep]) {
                    return Err("projector leaves layer".into());
                }
                for &u in &dual {
                    system.insert(equation(x, u, 0));
                    constraints += 1;
                }
            }
        }
    }
    if !immobile.equal(&Layer::span([1, 2, 4])) {
        return Err("P11 immobile span is not C".into());
    }
    if system.contains(equation(0, 0, 1)) {
        return Err("inconsistent transfer system".into());
    }
    let mut forced = 0;
    for x in bits(f.keep) {
        // C is fixed; h is fixed modulo C, with no mixing across copies.
        for j in (if x < 3 { 0 } else { 3 })..dim {
            if !system.contains(equation(1 << x, 1 << j, u32::from(x == j))) {
                return Err("transfer lower bound not forced".into());
            }
            forced += 1;
        }
    }
    let rank = Layer::span(f.p.iter().map(|&(_, v)| v & f.keep)).rank();
    if rank != 3 + 4 * f.h.len() || f.keep & 7 != 7 {
        return Err("projector rank mismatch".into());
    }
    Ok((
        json!({"p_nodes":p.len(),"s_nodes":s.len(),"p_star_numerators":star,
        "nonzero_immobile_nodes":fixed_nodes,"immobile_image_rank":immobile.rank()}),
        json!({"constraints":constraints,"constraint_rank":system.rank(),
            "affine_dimension":dim*dim-system.rank(),"forced_entries":forced,
            "projector_rank":rank}),
        rank,
    ))
}
