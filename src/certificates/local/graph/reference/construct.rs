//! Untrusted producer. Brillig input shapes suggest witness functions.
//! None of these guesses are assumptions of the identity checker.
use super::{
    algebra::{Atom, Form, radix},
    *,
};
use acir::circuit::brillig::{BrilligInputs, BrilligOutputs};

fn as_slot(form: &Form) -> Option<usize> {
    let (&Atom::Slot(i), &k) = form.first_key_value()? else {
        return None;
    };
    (form.len() == 1 && k == F::one()).then_some(i)
}

fn hint(
    op: &Opcode<F>,
    model: &Model,
    values: &Values,
    work: &mut usize,
) -> Option<Vec<(Witness, Recipe)>> {
    let Opcode::BrilligCall {
        inputs,
        outputs,
        predicate,
        ..
    } = op
    else {
        return None;
    };
    let targets = outputs
        .iter()
        .map(|o| match o {
            BrilligOutputs::Simple(w) => Some(*w),
            _ => None,
        })
        .collect::<Option<Vec<_>>>()?;
    let flag = model.evaluate(predicate, values, None, work)?;
    if flag.is_empty() {
        return Some(targets.into_iter().map(|w| (w, Recipe::Zero {})).collect());
    }
    let mut expr = |arg: &BrilligInputs<F>| {
        let BrilligInputs::Single(e) = arg else {
            return None;
        };
        model.evaluate(e, values, None, work)
    };
    match (targets.as_slice(), inputs.as_slice()) {
        (&[w], [x]) => Some(vec![(
            w,
            Recipe::Inverse {
                slot: as_slot(&expr(x)?)?,
            },
        )]),
        (&[a, b], [x, d]) => {
            let slot = as_slot(&expr(x)?)?;
            let den = expr(d)?;
            if den == Form::from([(Atom::One, radix())]) {
                return Some(vec![(a, Recipe::High { slot }), (b, Recipe::Low { slot })]);
            }
            let &q = model.divisions.get(&(slot, as_slot(&den)?))?;
            Some(vec![
                (a, Recipe::Slot { slot: q }),
                (b, Recipe::Slot { slot: q + 1 }),
            ])
        }
        _ => None,
    }
}

pub(super) fn find(
    c: &Circuit<F>,
    model: &Model,
    mut values: Values,
) -> Result<Vec<(u32, Recipe)>> {
    let mut proof = vec![];
    let mut work = 2_000_000;
    // Allow reordered definitions. Never assign a caller-bound input
    // or output, including via an apparent hint result.
    let all = crate::translate::circuit_witnesses(c);
    for _ in 0..16 {
        let start = values.len();
        for (row, op) in c.opcodes.iter().enumerate() {
            let guesses = match op {
                Opcode::BrilligCall { .. } => {
                    hint(op, model, &values, &mut work).unwrap_or_default()
                }
                Opcode::AssertZero(e) => {
                    let mut missing = e
                        .linear_combinations
                        .iter()
                        .filter(|(_, w)| !values.contains_key(w));
                    let Some(&(_, w)) = missing.next() else {
                        continue;
                    };
                    if missing.next().is_some() {
                        continue;
                    }
                    vec![(w, Recipe::Solve { row })]
                }
                _ => continue,
            };
            for (w, recipe) in guesses {
                if !values.contains_key(&w)
                    && let Some(v) = model.value(c, &values, w, recipe, &mut work)
                {
                    values.insert(w, v);
                    proof.push((w.0, recipe));
                }
            }
        }
        if values.len() == start || values.len() == all.len() {
            break;
        }
    }
    for w in all {
        if !values.contains_key(&w) {
            proof.push((w.0, Recipe::Zero {}));
        }
    }
    Ok(proof)
}
