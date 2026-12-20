//! Verify each parametrization by solving only the indicated square
//! blocks. No step can constrain a previously assigned parameter. Every
//! ACIR constraint is checked a second time on the resulting functions.
use super::*;

type Values = BTreeMap<Witness, Poly>;

pub(super) struct Checked {
    pub(super) values: Values,
    pub(super) free: usize,
    pub(super) checked: usize,
}

fn evaluate(
    e: &Expression<F>,
    values: &Values,
    columns: &BTreeMap<Witness, usize>,
    ring: &mut Ring,
) -> Result<(Vec<F>, Poly)> {
    ring.charge(1 + e.linear_combinations.len() + e.mul_terms.len())?;
    let mut row = vec![F::zero(); columns.len()];
    let mut p = Poly::new();
    add(&mut p, vec![], e.q_c);
    let known = |w: &Witness| values.get(w).ok_or_else(|| eyre!("unassigned w{}", w.0));
    for &(k, w) in &e.linear_combinations {
        if let Some(&i) = columns.get(&w) {
            row[i] += k;
        } else {
            ring.sum(&mut p, known(&w)?, k)?;
        }
    }
    for &(k, x, y) in &e.mul_terms {
        ring.product(&mut p, known(&x)?, known(&y)?, k)?;
    }
    Ok((row, p))
}

fn solve(
    c: &Circuit<F>,
    values: &mut Values,
    rows: &[usize],
    wires: &[u32],
    ring: &mut Ring,
) -> Result<()> {
    let n = rows.len();
    ensure!(
        (1..=BLOCK).contains(&n) && wires.len() == n,
        "invalid square block"
    );
    let columns: BTreeMap<_, _> = wires
        .iter()
        .enumerate()
        .map(|(i, &w)| (Witness(w), i))
        .collect();
    ensure!(
        columns.len() == n && columns.keys().all(|w| !values.contains_key(w)),
        "repeated block variable"
    );
    ring.charge(n * n * n)?;
    let mut matrix = Vec::with_capacity(n);
    for &id in rows {
        let Some(Opcode::AssertZero(e)) = c.opcodes.get(id) else {
            bail!("expected arithmetic row")
        };
        matrix.push(evaluate(e, values, &columns, ring)?);
    }
    // M*w+p=0. Only nonzero field constants serve as pivots.
    for i in 0..n {
        let j = (i..n)
            .find(|&j| !matrix[j].0[i].is_zero())
            .ok_or_else(|| eyre!("singular block"))?;
        matrix.swap(i, j);
        let inv = matrix[i].0[i].inverse();
        for v in &mut matrix[i].0[i..] {
            *v = *v * inv;
        }
        for v in matrix[i].1.values_mut() {
            *v = *v * inv;
        }
        let (before, tail) = matrix.split_at_mut(i);
        let (pivot, after) = tail.split_first_mut().unwrap();
        for (row, p) in before.iter_mut().chain(after) {
            let k = row[i];
            if k.is_zero() {
                continue;
            }
            for (v, &b) in row[i..].iter_mut().zip(&pivot.0[i..]) {
                *v -= k * b;
            }
            ring.sum(p, &pivot.1, -k)?;
        }
    }
    for (&w, (_, mut p)) in wires.iter().zip(matrix) {
        for k in p.values_mut() {
            *k = -*k;
        }
        ring.retain(&p)?;
        values.insert(Witness(w), p);
    }
    Ok(())
}

pub(super) fn check(
    c: &Circuit<F>,
    steps: &[Step],
    mut values: Values,
    ring: &mut Ring,
) -> Result<Checked> {
    let all = circuit_witnesses(c);
    ensure!(steps.len() <= all.len(), "too many parametrization steps");
    let mut free = 0;
    for step in steps {
        match step {
            Step::Free(id) => {
                let w = Witness(*id);
                ensure!(
                    all.contains(&w) && !values.contains_key(&w),
                    "invalid parameter"
                );
                values.insert(w, ring.fresh(None));
                free += 1;
            }
            Step::Solve { rows, wires } => solve(c, &mut values, rows, wires, ring)?,
        }
    }
    ensure!(
        values.keys().copied().eq(all),
        "incomplete witness inventory"
    );
    let mut checked = 0;
    for (id, op) in c.opcodes.iter().enumerate() {
        match op {
            Opcode::AssertZero(e) => {
                let (_, p) = evaluate(e, &values, &BTreeMap::new(), ring)?;
                ensure!(ring.identical(&p, &Poly::new())?, "unproved identity E{id}");
            }
            Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                input: FunctionInput::Witness(w),
                num_bits,
            }) => {
                ensure!(
                    ring.in_range(&values[w], *num_bits)?,
                    "unproved range E{id}"
                );
            }
            Opcode::BrilligCall { .. } => continue,
            _ => bail!("unsupported opcode E{id}"),
        }
        checked += 1;
    }
    Ok(Checked {
        values,
        free,
        checked,
    })
}
