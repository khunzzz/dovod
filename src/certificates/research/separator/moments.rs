//! T004 joint masses and T021 transversal alternatives, including W empty.
use super::{
    algebra::{bits, value},
    leaf::{Leaf, Weight, degree},
};
use color_eyre::eyre::Result;
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    leaf: Leaf,
    palette: Vec<Weight>,
    nonempty: bool,
}

// Rows of the system are indexed by monomials. Keep their values on the
// ENTIRE cube, so a contradiction returns a polynomial vanishing on E'.
fn solve(equations: &[(u128, bool)], support: u128) -> std::result::Result<u128, u128> {
    let mut pivots = [(0u128, false); 128];
    for &(mut row, mut rhs) in equations {
        while row & support != 0 {
            let k = (row & support).trailing_zeros() as usize;
            let (p, b) = pivots[k];
            if p == 0 {
                pivots[k] = (row, rhs);
                break;
            }
            row ^= p;
            rhs ^= b;
        }
        if row & support == 0 && rhs {
            return Err(row);
        }
    }
    let mut masses = 0u128;
    for (i, (p, b)) in pivots.into_iter().enumerate().rev() {
        if (p & masses).count_ones() % 2 != u32::from(b) {
            masses |= 1u128 << i;
        }
    }
    Ok(masses)
}

pub(super) fn anf(table: u128, size: usize) -> Vec<usize> {
    (0..size)
        .filter(|&m| bits(table).filter(|x| x & !m == 0).count() % 2 == 1)
        .collect()
}

impl Input {
    fn transversals(&self, subset: usize) -> Vec<Vec<usize>> {
        let s = self.leaf.separator;
        let mut classes: Vec<Vec<usize>> = vec![];
        let weights: Vec<_> = self.leaf.weights[..s]
            .iter()
            .chain(bits(subset as u128).map(|i| &self.palette[i]))
            .collect();
        for i in 0..self.leaf.loss.len() {
            let same = |c: &&mut Vec<usize>| {
                let j = c[0];
                weights
                    .iter()
                    .all(|w| w[i] * weights[0][j] == w[j] * weights[0][i])
            };
            if let Some(c) = classes.iter_mut().find(same) {
                c.push(i);
            } else {
                classes.push(vec![i]);
            }
        }
        classes.into_iter().fold(vec![vec![]], |prior, c| {
            prior
                .iter()
                .flat_map(|v| {
                    c.iter().map(move |&i| {
                        let mut q = v.clone();
                        q.push(i);
                        q
                    })
                })
                .collect()
        })
    }
    pub fn evaluate(self) -> Result<Value> {
        let l = &self.leaf;
        let rows = l.validate(&self.palette)?;
        let size = 1usize << l.weights.len();
        let fibers = 1usize << l.separator;
        let mut support = 0u128;
        let mut layer = vec![0u128; fibers];
        for x in 0..size {
            layer[x % fibers] |= 1u128 << x;
            if rows.iter().all(|&p| !value(p, x)) {
                support |= 1u128 << x;
            }
        }
        let k = l.loss.len();
        let degrees: Vec<_> = (0..size).map(|m| degree(&l.weights, m, k)).collect();
        // Coefficient of S^v in moment alpha = sum over s subset v and y superset alpha.
        let system = |j: &[usize]| {
            let mut eq: Vec<_> = layer.iter().map(|&t| (t, true)).collect();
            for m in fibers..size {
                let v = m % fibers;
                let a = m - v;
                if j.iter().any(|&i| degrees[v][i] > degrees[a][i] + l.loss[i]) {
                    let row = (0..size)
                        .filter(|&x| (x % fibers) & !v == 0 && x & a == a)
                        .fold(0, |r, x| r | (1u128 << x));
                    eq.push((row, false));
                }
            }
            eq
        };
        let joint = solve(&system(&(0..k).collect::<Vec<_>>()), support);
        let mut choices: Vec<_> = (0usize..1 << self.palette.len()).collect();
        choices.sort_by_key(|x| x.count_ones());
        let mut failure = None;
        'types: for subset in choices {
            for j in self.transversals(subset) {
                let eq = system(&j);
                let relax = subset == 0 && self.nonempty;
                for (s, &fiber) in layer
                    .iter()
                    .enumerate()
                    .take(if relax { fibers } else { 1 })
                {
                    let allowed = if relax { support | fiber } else { support };
                    if let Err(table) = solve(&eq, allowed) {
                        failure = Some(json!({
                            "types": bits(subset as u128).collect::<Vec<_>>(),
                            "profiles": j,
                            "relaxed": relax.then_some(s),
                            "dual": anf(table,size)
                        }));
                        break 'types;
                    }
                }
            }
        }
        Ok(json!({
            "mode": "moments",
            "joint": joint.is_ok(),
            "mass_points": joint.ok().map(|p|bits(p).collect::<Vec<_>>()),
            "joint_dual": joint.err().map(|p|anf(p,size)),
            "universal": failure.is_none(),
            "minimum_extra": failure.as_ref().and_then(|f|f["types"].as_array()).map(Vec::len),
            "failure": failure
        }))
    }
}
