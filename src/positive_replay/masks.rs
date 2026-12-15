//! A closed experiment on three direct assignments. No external program input.
use super::{F, Opcode, Program, VERSION};
use acir::AcirField;
use color_eyre::eyre::{Result, bail, ensure, eyre};
use serde::{Deserialize, Serialize};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Sample {
    wire: String,
    #[serde(deserialize_with = "Program::deserialize_program_base64")]
    bytecode: Program<F>,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
struct Coordinate {
    witness: u32,
    degree: u8,
    coefficients: [i32; 3],
    difference: Vec<i32>,
    separating_input: Option<u8>,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
struct Record {
    wire: String,
    arity: u32,
    coordinates: Vec<Coordinate>,
    mask: u8,
}

#[derive(Debug, PartialEq, Eq, Serialize)]
struct Packet {
    version: &'static str,
    records: Vec<Record>,
}

fn entries() -> Result<Vec<Sample>> {
    let samples: Vec<Sample> = serde_json::from_str(include_str!("masks.json"))?;
    ensure!(
        samples.len() == 30 && samples.windows(2).all(|p| p[0].wire < p[1].wire),
        "mask catalog order"
    );
    Ok(samples)
}

// Only small signed residues are used in these outputs. Do not truncate.
fn signed(x: F) -> Result<i32> {
    if let Ok(n) = i32::try_from(crate::field::to_biguint(x)) {
        return Ok(n);
    }
    Ok(-i32::try_from(crate::field::to_biguint(-x)).map_err(|_| eyre!("not a small residue"))?)
}

fn extract(entry: &Sample) -> Result<Record> {
    let [f] = entry.bytecode.functions.as_slice() else {
        bail!("expected one circuit")
    };
    ensure!(
        entry.bytecode.unconstrained_functions.is_empty() && f.private_parameters.is_empty(),
        "unexpected parameters or other functions"
    );
    let arity: u32 = match f.public_parameters.indices().as_slice() {
        [] => 0,
        [0] => 1,
        _ => bail!("mask input"),
    };
    ensure!(
        f.opcodes.len() == 3 && f.return_values.indices() == [arity, arity + 1, arity + 2],
        "mask outputs"
    );
    let mut mask = 0u8;
    let mut coordinates = Vec::with_capacity(3);
    for (j, op) in f.opcodes.iter().enumerate() {
        let Opcode::AssertZero(eq) = op else {
            bail!("expected direct equality")
        };
        let witness = arity + j as u32;
        let mut pivot = None;
        let mut linear = F::zero();
        let mut square = F::zero();
        for &(k, w) in &eq.linear_combinations {
            if w.witness_index() == witness {
                ensure!(
                    pivot.is_none() && k != F::zero(),
                    "nonzero single output pivot"
                );
                pivot = Some(k);
            } else {
                ensure!(arity == 1 && w.witness_index() == 0, "foreign linear term");
                linear += k;
            }
        }
        for &(k, x, y) in &eq.mul_terms {
            ensure!(
                arity == 1 && x.witness_index() == 0 && y.witness_index() == 0,
                "expected input square"
            );
            square += k;
        }
        // pivot * output + constant + linear*x + square*x^2 = 0
        let scale = -pivot.ok_or_else(|| eyre!("missing output"))?.inverse();
        let [c, b, a] = [eq.q_c, linear, square].map(|v| v * scale);
        let degree = if a != F::zero() {
            2
        } else {
            u8::from(b != F::zero())
        };
        let mut difference = Vec::new();
        let mut separating_input = None;
        if arity == 1 {
            for n in [1u8, 2] {
                let t = F::from(u32::from(n));
                let delta = t * (b + t * a);
                difference.push(signed(delta)?);
                if delta != F::zero() && separating_input.is_none() {
                    separating_input = Some(n);
                }
            }
        }
        ensure!(
            (degree == 0) == separating_input.is_none(),
            "inconsistent differences"
        );
        if degree == 0 {
            mask |= 1 << j;
        }
        coordinates.push(Coordinate {
            witness,
            degree,
            coefficients: [signed(c)?, signed(b)?, signed(a)?],
            difference,
            separating_input,
        });
    }
    Ok(Record {
        wire: entry.wire.clone(),
        arity,
        coordinates,
        mask,
    })
}

fn prove(jobs: u8) -> Result<Packet> {
    ensure!((1..=2).contains(&jobs), "mask jobs");
    let samples = entries()?;
    let part = |xs: &[Sample]| xs.iter().map(extract).collect::<Result<Vec<_>>>();
    let records = if jobs == 1 {
        part(&samples)?
    } else {
        let (left, right) = samples.split_at(samples.len() / 2);
        std::thread::scope(|scope| -> Result<_> {
            let worker = scope.spawn(|| part(right));
            let mut rows = part(left)?;
            rows.extend(worker.join().map_err(|_| eyre!("mask worker failed"))??);
            Ok(rows)
        })?
    };
    Ok(Packet {
        version: VERSION,
        records,
    })
}

pub(crate) fn run(jobs: u8) -> Result<()> {
    println!("{}", serde_json::to_string(&prove(jobs)?)?);
    Ok(())
}

#[cfg(test)]
mod tests;
