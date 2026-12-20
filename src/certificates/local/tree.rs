//! A spanning tree of binary residuals expresses each difference as a
//! nonzero multiple of one root. One additional row can force that root
//! to zero. The certificate stores only ACIR row IDs, in traversal order.
use super::{BTreeMap, BTreeSet, Circuit, F, Known, Trace, Witness, math, residual};
use acir::AcirField;
use color_eyre::eyre::{Result, ensure, eyre};

pub(super) type Pairs = BTreeMap<(Witness, Witness), (usize, F, F)>;

// Δw = (n/d) Δroot. Keep the denominator to avoid one inversion per edge.
#[derive(Clone, Copy)]
struct Ratio {
    n: F,
    d: F,
}
impl Ratio {
    fn one() -> Self {
        Self {
            n: F::one(),
            d: F::one(),
        }
    }
    fn along(self, a: F, b: F) -> Self {
        Self {
            n: -a * self.n,
            d: b * self.d,
        }
    }
}

pub(super) fn find(
    pairs: &Pairs,
    known: &Known,
    fuel: &mut usize,
) -> Vec<(Vec<usize>, Vec<Witness>)> {
    if pairs.len() < 3 || pairs.len() > *fuel {
        return vec![];
    }
    *fuel -= pairs.len();
    let mut edges = BTreeMap::<Witness, Vec<(Witness, usize, F, F)>>::new();
    for (&(x, y), &(id, a, b)) in pairs {
        if !known.wires.contains(&x) && !known.wires.contains(&y) {
            edges.entry(x).or_default().push((y, id, a, b));
            edges.entry(y).or_default().push((x, id, b, a));
        }
    }
    let mut out = vec![];
    while let Some((&root, _)) = edges.first_key_value() {
        let mut weights = BTreeMap::from([(root, Ratio::one())]);
        let mut stack = vec![root];
        let mut rows = vec![];
        let mut closing = None;
        while let Some(x) = stack.pop() {
            let from = weights[&x];
            for (y, id, a, b) in edges.remove(&x).unwrap_or_default() {
                let next = from.along(a, b);
                if let Some(&old) = weights.get(&y) {
                    if old.n * next.d != next.n * old.d {
                        closing.get_or_insert(id);
                    }
                } else {
                    weights.insert(y, next);
                    rows.push(id);
                    stack.push(y);
                }
            }
        }
        if let Some(id) = closing {
            rows.push(id);
            out.push((rows, weights.into_keys().collect()));
        }
    }
    out
}

/// No graph search. The first row fixes a choice of root, each subsequent
/// tree row must introduce exactly one new vertex, and the final row must
/// give a nonzero coefficient on Δroot. Use one immutable known prefix.
pub(super) fn check(
    c: &Circuit<F>,
    known: &Known,
    rows: &[usize],
    used: &mut BTreeSet<usize>,
    trace: Option<&Trace>,
) -> Result<Vec<Witness>> {
    ensure!(
        (3..=c.opcodes.len()).contains(&rows.len()),
        "invalid affine tree length"
    );
    let mut weights = BTreeMap::new();
    for (i, &id) in rows.iter().enumerate() {
        ensure!(used.insert(id), "repeated local opcode");
        let row = residual(c, id, known).ok_or_else(|| eyre!("invalid affine tree row"))?;
        let &[(x, a), (y, b)] = row.as_slice() else {
            return Err(eyre!("expected two nonzero affine tree columns"));
        };
        if let Some(t) = trace {
            math::equation(t, c, id);
        }
        if i == 0 {
            weights.insert(x, Ratio::one());
        }
        match (weights.get(&x).copied(), weights.get(&y).copied()) {
            (Some(u), Some(v)) if i + 1 == rows.len() => {
                let k = a * u.n * v.d + b * v.n * u.d;
                ensure!(!k.is_zero(), "singular affine tree");
                if let Some(t) = trace {
                    t.log(
                        4,
                        "affine-tree",
                        format_args!(
                            "E{id} forces the root difference to zero ({} wires)",
                            weights.len()
                        ),
                    );
                }
                return Ok(weights.into_keys().collect());
            }
            (Some(u), None) => {
                weights.insert(y, u.along(a, b));
            }
            (None, Some(v)) => {
                weights.insert(x, v.along(b, a));
            }
            _ => return Err(eyre!("invalid affine tree order")),
        }
    }
    Err(eyre!("missing closing affine tree row"))
}

#[cfg(test)]
mod tests {
    use super::*;
    use acir::{circuit::Opcode, native_types::Expression};

    // Integer row elimination, independent of the graph and field code.
    // Every minor is bounded by 4! * 2^4, so rank agrees with BN254.
    fn rank(mut m: [[i64; 4]; 6]) -> usize {
        let mut r = 0;
        for col in 0..4 {
            let Some(p) = (r..6).find(|&i| m[i][col] != 0) else {
                continue;
            };
            m.swap(r, p);
            let pivot = m[r];
            for row in &mut m[r + 1..] {
                let k = row[col];
                for j in col..4 {
                    row[j] = row[j] * pivot[col] - pivot[j] * k;
                }
            }
            r += 1;
        }
        r
    }

    #[test]
    fn four_vertex_graphs_agree_with_integer_rank() {
        let known = Known::default();
        for code in 0..4096 {
            let mut c = Circuit::default();
            let mut pairs = Pairs::new();
            let mut m = [[0; 4]; 6];
            for (i, (x, y)) in [(0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3)]
                .into_iter()
                .enumerate()
            {
                let k = [0, 1, -1, 2][(code >> (2 * i)) & 3usize];
                if k == 0 {
                    continue;
                }
                m[i][x] = k;
                m[i][y] = -1;
                let (x, y) = (Witness(x as u32), Witness(y as u32));
                let a = if k < 0 { -F::one() } else { F::from(k as u32) };
                let mut e = Expression::default();
                e.push_addition_term(a, x);
                e.push_addition_term(-F::one(), y);
                pairs.insert((x, y), (c.opcodes.len(), a, -F::one()));
                c.opcodes.push(Opcode::AssertZero(e));
            }
            let mut proved = BTreeSet::new();
            let mut used = BTreeSet::new();
            let mut fuel = 6;
            for (rows, wires) in find(&pairs, &known, &mut fuel) {
                let checked = check(&c, &known, &rows, &mut used, None).unwrap();
                assert_eq!(checked, wires);
                proved.extend(checked);
            }
            for j in 0..4 {
                let mut other = m;
                for row in &mut other {
                    row[j] = 0;
                }
                assert_eq!(
                    proved.contains(&Witness(j as u32)),
                    rank(other) < rank(m),
                    "case {code} w{j}"
                );
            }
        }
    }
}
