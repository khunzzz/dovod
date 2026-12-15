//! Candidate construction only for the embedded, version-locked positive fixtures.
//! Exact coefficient checks and ordered definitions in the parent remain mandatory.
use super::{Entry, Reference};
use acir::{AcirField, FieldElement as F, circuit::Opcode};
use color_eyre::eyre::{Result, bail, ensure, eyre};

// Newton forward interpolation over the field, on consecutive nodes starting at zero.
pub(super) fn interpolate(samples: &[F]) -> Result<Vec<u32>> {
    ensure!((1..=5).contains(&samples.len()), "node count");
    let mut diff = samples.to_vec();
    let mut basis = vec![F::one()];
    let mut out = vec![F::zero(); samples.len()];
    for k in 0..samples.len() {
        for (v, b) in out.iter_mut().zip(&basis) {
            *v += diff[0] * *b;
        }
        if k + 1 == samples.len() {
            break;
        }
        diff = diff.windows(2).map(|p| p[1] - p[0]).collect();
        let mut next = vec![F::zero(); basis.len() + 1];
        let inv = F::from(k as u32 + 1).inverse();
        for (i, b) in basis.iter().enumerate() {
            next[i] -= *b * F::from(k as u32) * inv;
            next[i + 1] += *b * inv;
        }
        basis = next;
    }
    while out.len() > 1 && out.last() == Some(&F::zero()) {
        out.pop();
    }
    out.into_iter()
        .map(|x| {
            u32::try_from(crate::field::to_biguint(x))
                .map_err(|_| eyre!("coefficient outside receipt"))
        })
        .collect()
}
fn eval(p: &[u32], x: F) -> F {
    p.iter().rev().fold(F::zero(), |v, &c| v * x + F::from(c))
}
fn known(table: &[Vec<u32>], index: usize) -> Result<&[u32]> {
    table
        .get(index)
        .filter(|p| !p.is_empty())
        .map(Vec::as_slice)
        .ok_or_else(|| eyre!("missing argument"))
}
pub(super) fn construct(r: Reference) -> Result<Entry> {
    build(r, |_, _, _| {})
}
// Observe actual sample counts in tests without changing the receipt schema.
pub(super) fn build(r: Reference, mut observe: impl FnMut(usize, usize, usize)) -> Result<Entry> {
    let functions = &r.bytecode.functions;
    ensure!((2..=3).contains(&functions.len()), "closed series");
    let mut coefficients: Vec<Vec<Vec<u32>>> = vec![vec![]; functions.len()];
    let mut trace = Vec::new();
    for (i, f) in functions.iter().enumerate().rev() {
        let mut tab = vec![vec![]; f.opcodes.len() + 1];
        tab[0] = vec![0, 1];
        for op in &f.opcodes {
            let (w, kind, nodes) = match op {
                Opcode::Call {
                    id,
                    inputs,
                    outputs,
                    ..
                } => {
                    let ([a], [b]) = (inputs.as_slice(), outputs.as_slice()) else {
                        bail!("call arity")
                    };
                    let arg = known(&tab, a.witness_index() as usize)?;
                    let helper = known(
                        coefficients
                            .get(id.as_usize())
                            .ok_or_else(|| eyre!("helper"))?,
                        1,
                    )?;
                    let d = (arg.len() - 1) * (helper.len() - 1);
                    ensure!(d <= 4 && helper.len() <= 3, "composition degree");
                    let v = (0..=d)
                        .map(|t| eval(helper, eval(arg, F::from(t as u32))))
                        .collect::<Vec<_>>();
                    (b.witness_index() as usize, "apply", v)
                }
                Opcode::AssertZero(eq) => {
                    let mut d = 0;
                    let mut pivot = None;
                    let mut scale = F::zero();
                    let mut lin = Vec::new();
                    let mut mul = Vec::new();
                    for &(a, x) in &eq.linear_combinations {
                        let j = x.witness_index() as usize;
                        let p = tab.get(j).ok_or_else(|| eyre!("range"))?;
                        if p.is_empty() {
                            ensure!(*pivot.get_or_insert(j) == j, "multiple unknowns");
                            scale += a;
                        } else {
                            d = d.max(p.len() - 1);
                            lin.push((a, p));
                        }
                    }
                    for &(a, x, y) in &eq.mul_terms {
                        let u = known(&tab, x.witness_index() as usize)?;
                        let v = known(&tab, y.witness_index() as usize)?;
                        d = d.max(u.len() + v.len() - 2);
                        mul.push((a, u, v));
                    }
                    let j = pivot.ok_or_else(|| eyre!("no pivot"))?;
                    ensure!(scale != F::zero() && d <= 4, "row degree or pivot");
                    let factor = -scale.inverse();
                    let v = (0..=d)
                        .map(|t| {
                            let x = F::from(t as u32);
                            let mut val = eq.q_c;
                            for &(a, p) in &lin {
                                val += a * eval(p, x);
                            }
                            for &(a, p, q) in &mul {
                                val += a * eval(p, x) * eval(q, x);
                            }
                            factor * val
                        })
                        .collect::<Vec<_>>();
                    (j, "row", v)
                }
                _ => bail!("outside positive fixtures"),
            };
            let cell = tab.get_mut(w).ok_or_else(|| eyre!("position"))?;
            ensure!(cell.is_empty(), "duplicate");
            *cell = interpolate(&nodes)?;
            observe(i, w, nodes.len());
            trace.push((i, w, kind.to_owned()));
        }
        ensure!(tab.iter().all(|v| !v.is_empty()), "incomplete");
        coefficients[i] = tab;
    }
    Ok(Entry {
        id: r.id,
        sha: r.sha,
        bytecode: r.bytecode,
        coefficients,
        trace,
    })
}
