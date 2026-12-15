//! Formal inverses on the closed RND-030 catalog. No user-provided circuits.
use super::*;
use std::collections::BTreeSet;

#[cfg(test)]
mod tests;

type Powers = [u8; 3];
type Poly = BTreeMap<Powers, F>;
type Map = [Poly; 3];
type Encoded = Vec<Vec<[i32; 4]>>;

#[derive(Serialize)]
struct Record {
    id: String,
    wire: String,
    degree: u8,
    forward: Encoded,
    inverse: Encoded,
}
#[derive(Serialize)]
struct Packet {
    version: &'static str,
    records: Vec<Record>,
    inverse_matches: Vec<Vec<usize>>,
}

fn entries() -> Result<Vec<Reference>> {
    Ok(serde_json::from_str(include_str!("triples.json"))?)
}
fn variables() -> Map {
    std::array::from_fn(|i| {
        let mut e = [0; 3];
        e[i] = 1;
        Poly::from([(e, F::one())])
    })
}
fn add_term(p: &mut Poly, e: Powers, c: F) {
    let v = p.get(&e).copied().unwrap_or_else(F::zero) + c;
    if v == F::zero() {
        p.remove(&e);
    } else {
        p.insert(e, v);
    }
}
// Degrees are bounded by three in the catalog and nine after substitution.
// Do not truncate higher-degree monomials to force a successful identity.
fn product(p: &Poly, q: &Poly) -> Poly {
    let mut out = Poly::new();
    for (e, a) in p {
        for (f, b) in q {
            add_term(&mut out, std::array::from_fn(|i| e[i] + f[i]), *a * *b);
        }
    }
    out
}
fn compose(outer: &Map, inner: &Map) -> Map {
    std::array::from_fn(|k| {
        let mut result = Poly::new();
        for (e, c) in &outer[k] {
            let mut term = Poly::from([([0; 3], *c)]);
            for (exp, p) in e.iter().zip(inner) {
                for _ in 0..*exp {
                    term = product(&term, p);
                }
            }
            for (index, v) in term {
                add_term(&mut result, index, v);
            }
        }
        result
    })
}
fn degree(f: &Map) -> u8 {
    f.iter()
        .flat_map(|p| p.keys())
        .map(|e| e.iter().sum())
        .max()
        .unwrap_or(0)
}
fn encode(f: &Map) -> Result<Encoded> {
    f.iter()
        .map(|p| {
            p.iter()
                .map(|(&[x, y, z], &c)| {
                    let signed = if let Ok(a) = i32::try_from(crate::field::to_biguint(c)) {
                        a
                    } else {
                        -i32::try_from(crate::field::to_biguint(-c))
                            .map_err(|_| eyre!("large coefficient"))?
                    };
                    Ok([x.into(), y.into(), z.into(), signed])
                })
                .collect()
        })
        .collect()
}

// Interpret only the fixed linkage: two unconditional calls followed by three
// copies. Each helper has three assignments, with exactly one mixed product.
fn extract(entry: &Reference) -> Result<Map> {
    let program = &entry.bytecode;
    ensure!(
        program.functions.len() == 3 && program.unconstrained_functions.is_empty(),
        "triple program"
    );
    let mut current = variables();
    for (i, f) in program.functions.iter().enumerate() {
        let private: Vec<_> = f
            .private_parameters
            .iter()
            .map(|w| w.witness_index())
            .collect();
        let public = f.public_parameters.indices();
        ensure!(
            f.return_values.indices() == [3, 4, 5]
                && if i == 0 {
                    private.is_empty() && public == [0, 1, 2]
                } else {
                    public.is_empty() && private == [0, 1, 2]
                },
            "triple interface"
        );
        if i == 0 {
            ensure!(f.opcodes.len() == 5, "main size");
            for (j, op) in f.opcodes[..2].iter().enumerate() {
                let Opcode::Call {
                    id,
                    inputs,
                    outputs,
                    predicate,
                } = op
                else {
                    bail!("expected call")
                };
                let start = if j == 0 { 0 } else { 6 };
                let end = if j == 0 { 6 } else { 9 };
                ensure!(
                    id.as_usize() == j + 1
                        && predicate.q_c == F::one()
                        && predicate.linear_combinations.is_empty()
                        && predicate.mul_terms.is_empty(),
                    "callee"
                );
                ensure!(
                    inputs
                        .iter()
                        .map(|w| w.witness_index())
                        .eq(start..start + 3)
                        && outputs.iter().map(|w| w.witness_index()).eq(end..end + 3),
                    "call slots"
                );
            }
            for (j, op) in f.opcodes[2..].iter().enumerate() {
                let Opcode::AssertZero(eq) = op else {
                    bail!("expected copy")
                };
                ensure!(
                    eq.q_c == F::zero()
                        && eq.mul_terms.is_empty()
                        && eq.linear_combinations.len() == 2,
                    "copy form"
                );
                let mut terms = eq.linear_combinations.clone();
                terms.sort_by_key(|t| t.1.witness_index());
                let [(a, x), (b, y)] = [terms[0], terms[1]];
                ensure!(
                    x.witness_index() == 3 + j as u32
                        && y.witness_index() == 9 + j as u32
                        && a != F::zero()
                        && a + b == F::zero(),
                    "copy binding"
                );
            }
            continue;
        }
        ensure!(f.opcodes.len() == 3, "helper size");
        let mut local = std::array::from_fn(|_| Poly::new());
        let mut mixed = 0;
        for (j, op) in f.opcodes.iter().enumerate() {
            let Opcode::AssertZero(eq) = op else {
                bail!("expected assignment")
            };
            let mut pivot = None;
            let out = &mut local[j];
            add_term(out, [0; 3], eq.q_c);
            for &(a, w) in &eq.linear_combinations {
                let k = w.witness_index() as usize;
                if k < 3 {
                    let mut e = [0; 3];
                    e[k] = 1;
                    add_term(out, e, a);
                } else {
                    ensure!(
                        k == j + 3 && a != F::zero() && pivot.replace(a).is_none(),
                        "output pivot"
                    );
                }
            }
            for &(v, x, y) in &eq.mul_terms {
                let (x, y) = (x.witness_index() as usize, y.witness_index() as usize);
                ensure!(x < 3 && y < 3 && x != y && v != F::zero(), "mixed term");
                let mut e = [0; 3];
                e[x] = 1;
                e[y] = 1;
                add_term(out, e, v);
                mixed += 1;
            }
            let scale = -pivot.ok_or_else(|| eyre!("missing pivot"))?.inverse();
            for a in out.values_mut() {
                *a = *a * scale;
            }
        }
        ensure!(mixed == 1, "mixed count");
        current = compose(&local, &current);
    }
    ensure!((1..=3).contains(&degree(&current)), "catalog degree");
    Ok(current)
}

fn validate(items: &[Reference], jobs: u8) -> Result<Packet> {
    ensure!(
        items.len() == 12 && (1..=2).contains(&jobs),
        "catalog size or jobs"
    );
    let mut ids = BTreeSet::new();
    let mut wires = BTreeSet::new();
    for e in items {
        ensure!(ids.insert(&e.id) && wires.insert(&e.sha), "duplicate entry");
    }
    let maps = items.iter().map(extract).collect::<Result<Vec<_>>>()?;
    let unit = variables();
    // Compute each ordered pair exactly once. A match requires both directions.
    let lane = |start: usize| {
        (start..maps.len())
            .step_by(jobs as usize)
            .map(|i| {
                let row = maps
                    .iter()
                    .map(|inner| compose(&maps[i], inner) == unit)
                    .collect::<Vec<_>>();
                (i, row)
            })
            .collect::<Vec<_>>()
    };
    let mut pairs = if jobs == 1 {
        lane(0)
    } else {
        std::thread::scope(|scope| -> Result<_> {
            let other = scope.spawn(|| lane(1));
            let mut rows = lane(0);
            rows.extend(other.join().map_err(|_| eyre!("triple worker failed"))?);
            Ok(rows)
        })?
    };
    pairs.sort_by_key(|r| r.0);
    let mut records = Vec::new();
    let mut inverse_matches = Vec::new();
    for (i, e) in items.iter().enumerate() {
        let matches: Vec<_> = (0..maps.len())
            .filter(|&j| pairs[i].1[j] && pairs[j].1[i])
            .collect();
        let &first = matches
            .first()
            .ok_or_else(|| eyre!("no inverse in catalog"))?;
        ensure!(
            matches.iter().all(|&j| maps[j] == maps[first]),
            "inconsistent inverses"
        );
        records.push(Record {
            id: e.id.clone(),
            wire: e.sha.clone(),
            degree: degree(&maps[i]),
            forward: encode(&maps[i])?,
            inverse: encode(&maps[first])?,
        });
        inverse_matches.push(matches);
    }
    Ok(Packet {
        version: VERSION,
        records,
        inverse_matches,
    })
}
fn prove(jobs: u8) -> Result<Packet> {
    validate(&entries()?, jobs)
}
pub(crate) fn run(jobs: u8) -> Result<()> {
    println!("{}", serde_json::to_string(&prove(jobs)?)?);
    Ok(())
}
