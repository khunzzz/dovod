//! Integer packing experiment on the four already-admitted RND-009 layouts.
//! This produces a candidate, never a verdict. No file or general program API.
use super::{Entry, Reference};
use acir::{AcirField, FieldElement as F, circuit::Opcode};
use color_eyre::eyre::{Result, ensure, eyre};

fn digits(mut n: u64, base: u32) -> Vec<u32> {
    let mut a = Vec::new();
    loop {
        a.push((n % u64::from(base)) as u32);
        n /= u64::from(base);
        if n == 0 {
            return a;
        }
    }
}

// The last circuit in this closed series computes f(t)=t^2+c. Read its
// constant, not its name. Other circuits have one of four known shapes.
// Bounds: B<=256, c<=11, largest scalar (256^2+11)^2+12 fits u64.
pub(super) fn make_entry(r: Reference, base: u32) -> Result<Entry> {
    ensure!((2..=256).contains(&base), "outside packing experiment");
    let fs = &r.bytecode.functions;
    ensure!((2..=3).contains(&fs.len()), "wrong arity");
    let last = fs.len() - 1;
    let [Opcode::AssertZero(row)] = fs[last].opcodes.as_slice() else {
        return Err(eyre!("expected square helper"));
    };
    let c = crate::field::to_usize(-row.q_c).ok_or_else(|| eyre!("constant"))?;
    ensure!(
        matches!(c, 1 | 2 | 3 | 5 | 7 | 11),
        "wrong teaching constant"
    );
    let b = u64::from(base);
    let f = |x: u64| x * x + c as u64;
    let mut coefficients = vec![Vec::new(); fs.len()];
    let mut trace = Vec::new();
    for (i, func) in fs.iter().enumerate().rev() {
        let mut values = vec![None; func.opcodes.len() + 1];
        values[0] = Some(b);
        for op in &func.opcodes {
            let (slot, v, kind) = match op {
                Opcode::Call {
                    id,
                    inputs,
                    outputs,
                    ..
                } => {
                    let ([x], [y]) = (inputs.as_slice(), outputs.as_slice()) else {
                        return Err(eyre!("call shape"));
                    };
                    let x = values
                        .get(x.witness_index() as usize)
                        .copied()
                        .flatten()
                        .ok_or_else(|| eyre!("argument"))?;
                    ensure!(x <= 256 * 256 + 11, "outside teaching range");
                    let y_value = match (i, id.as_usize(), last) {
                        (0, 1, 1) | (1, 2, 2) => f(x),
                        (0, 1, 2) => f(x) + 2,
                        _ => return Err(eyre!("call outside series")),
                    };
                    (y.witness_index() as usize, y_value, "apply")
                }
                Opcode::AssertZero(eq) => {
                    // Only constants and additions occur outside the leaf.
                    if i == last {
                        (1, f(b), "row")
                    } else {
                        ensure!(eq.mul_terms.is_empty(), "unexpected product");
                        let mut total = eq.q_c;
                        let mut next = None;
                        for &(a, x) in &eq.linear_combinations {
                            let w = x.witness_index() as usize;
                            if let Some(t) = values.get(w).ok_or_else(|| eyre!("index"))? {
                                total += a * F::from(*t);
                            } else {
                                ensure!(
                                    (a == F::one() || a == -F::one())
                                        && next.replace((w, a)).is_none(),
                                    "expected signed unit"
                                );
                            }
                        }
                        let (w, unit) = next.ok_or_else(|| eyre!("missing sum"))?;
                        let result = u64::try_from(crate::field::to_biguint(-unit * total))?;
                        (w, result, "row")
                    }
                }
                _ => return Err(eyre!("outside teaching layouts")),
            };
            let cell = values.get_mut(slot).ok_or_else(|| eyre!("slot"))?;
            ensure!(cell.replace(v).is_none(), "duplicate slot");
            trace.push((i, slot, kind.to_owned()));
        }
        coefficients[i] = values
            .into_iter()
            .map(|v| {
                v.map(|x| digits(x, base))
                    .ok_or_else(|| eyre!("missing value"))
            })
            .collect::<Result<_>>()?;
    }
    Ok(Entry {
        id: r.id,
        sha: r.sha,
        bytecode: r.bytecode,
        coefficients,
        trace,
    })
}
