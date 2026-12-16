//! Verify a supplied f - h = sum A_i G_i in the formal BN254 polynomial ring.
//! The equations are part of the input, not inferred from a circuit or solver.

use acir::{AcirField, FieldElement as F};
use color_eyre::eyre::{Result, WrapErr, ensure};
use serde::{Deserialize, Serialize};
use std::{
    collections::BTreeMap,
    fs::File,
    io::{self, Read},
    path::Path,
};

mod affine;

const SCHEMA: &str = "dovod-weighted-bn254-v1";
const MAX_BYTES: usize = 1 << 20;
const MAX_PRODUCTS: usize = 65_536;

type Terms = Vec<(i64, Vec<u16>)>;
type Polynomial = BTreeMap<Vec<u32>, F>;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Bundle {
    schema: String,
    variables: usize,
    inputs: usize,
    observation: Terms,
    generators: Vec<Terms>,
    certificates: Vec<Certificate>,
    profiles: Vec<Profile>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Certificate {
    h: Terms,
    multipliers: Vec<Terms>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Profile {
    weights: Vec<u32>,
    budget: u64,
}

#[derive(Serialize)]
struct Report {
    schema: &'static str,
    verified_identities: usize,
    costs: Vec<Vec<u64>>,
    joint_indices: Vec<usize>,
    #[serde(skip_serializing_if = "Option::is_none")]
    affine: Option<affine::Optimum>,
}

fn accumulate(poly: &mut Polynomial, powers: Vec<u32>, coefficient: F) {
    let value = poly.entry(powers).or_insert_with(F::zero);
    *value += coefficient;
}

fn canonical(terms: Terms, width: usize) -> Result<Polynomial> {
    let mut poly = Polynomial::new();
    for (coefficient, powers) in terms {
        ensure!(powers.len() == width, "expected {width} exponents per term");
        let value = F::from(coefficient.unsigned_abs());
        accumulate(
            &mut poly,
            powers.into_iter().map(u32::from).collect(),
            if coefficient < 0 { -value } else { value },
        );
    }
    poly.retain(|_, value| !value.is_zero());
    Ok(poly)
}

// The width is at most 64, input exponents are u16 and weights u32.
// Even a product of two terms therefore has degree strictly below 2^55.
fn degrees(poly: &Polynomial, profiles: &[Profile]) -> Vec<u64> {
    profiles
        .iter()
        .map(|profile| {
            poly.keys()
                .map(|exponents| {
                    exponents
                        .iter()
                        .zip(&profile.weights)
                        .map(|(&e, &w)| u64::from(e) * u64::from(w))
                        .sum()
                })
                .max()
                .unwrap_or(0)
        })
        .collect()
}

fn verify(bundle: Bundle, combine: bool) -> Result<Report> {
    let Bundle {
        schema,
        variables,
        inputs,
        observation,
        generators,
        certificates,
        profiles,
    } = bundle;
    ensure!(schema == SCHEMA, "expected schema {SCHEMA}");
    ensure!(
        (1..=64).contains(&variables) && inputs <= variables,
        "invalid variable counts"
    );
    ensure!(
        (1..=256).contains(&generators.len()),
        "expected 1..=256 generators"
    );
    ensure!(
        (1..=64).contains(&certificates.len()),
        "expected 1..=64 certificates"
    );
    ensure!(
        (1..=64).contains(&profiles.len()),
        "expected 1..=64 profiles"
    );
    ensure!(
        profiles.iter().all(|p| p.weights.len() == variables),
        "invalid weights length"
    );
    let observation = canonical(observation, variables)?;
    let generators = generators
        .into_iter()
        .map(|terms| {
            let g = canonical(terms, variables)?;
            ensure!(!g.is_empty(), "zero generator");
            let scores = degrees(&g, &profiles);
            Ok((g, scores))
        })
        .collect::<Result<Vec<_>>>()?;
    let mut costs = Vec::new();
    let mut joint_indices = Vec::new();
    let mut labels = combine.then(affine::Labels::new);
    let mut remaining = MAX_PRODUCTS;
    for (index, certificate) in certificates.into_iter().enumerate() {
        ensure!(
            certificate.multipliers.len() == generators.len(),
            "certificate {index}: wrong number of multipliers"
        );
        let h = canonical(certificate.h, variables)?;
        ensure!(
            h.keys().all(|a| a[inputs..].iter().all(|&e| e == 0)),
            "certificate {index}: h must depend only on inputs"
        );
        let mut residual = observation.clone();
        for (a, c) in h {
            accumulate(&mut residual, a, -c);
        }
        let mut row = vec![0; profiles.len()];
        for (generator, (terms, (g, g_cost))) in certificate
            .multipliers
            .into_iter()
            .zip(&generators)
            .enumerate()
        {
            let a = canonical(terms, variables)?;
            if a.is_empty() {
                continue;
            }
            ensure!(
                a.len() <= remaining / g.len(),
                "bundle exceeds {MAX_PRODUCTS} term products"
            );
            remaining -= a.len() * g.len();
            // Over a field the leading weighted parts multiply without vanishing.
            // Charge each product before adding it to the other equations.
            for ((cost, &gd), ad) in row.iter_mut().zip(g_cost).zip(degrees(&a, &profiles)) {
                *cost = (*cost).max(gd + ad);
            }
            for (alpha, u) in a {
                if let Some(labels) = &mut labels {
                    labels
                        .entry((generator, alpha.clone()))
                        .or_default()
                        .push((index, u));
                }
                for (beta, &v) in g {
                    let exp = alpha.iter().zip(beta).map(|(x, y)| x + y).collect();
                    accumulate(&mut residual, exp, -(u * v));
                }
            }
        }
        ensure!(
            residual.values().all(|x| x.is_zero()),
            "certificate {index}: polynomial identity failed"
        );
        if row.iter().zip(&profiles).all(|(&d, p)| d <= p.budget) {
            joint_indices.push(index);
        }
        costs.push(row);
    }
    let affine = labels
        .map(|terms| affine::solve(terms, costs.len(), &generators, &profiles))
        .transpose()?;
    Ok(Report {
        schema: SCHEMA,
        verified_identities: costs.len(),
        costs,
        joint_indices,
        affine,
    })
}

pub(crate) fn run(path: &Path, combine: bool) -> Result<()> {
    let input: Box<dyn Read> = if path == Path::new("-") {
        Box::new(io::stdin().lock())
    } else {
        Box::new(File::open(path).wrap_err_with(|| format!("cannot open {}", path.display()))?)
    };
    let mut bytes = Vec::new();
    input.take((MAX_BYTES + 1) as u64).read_to_end(&mut bytes)?;
    ensure!(
        bytes.len() <= MAX_BYTES,
        "proof bundle exceeds {MAX_BYTES} bytes"
    );
    let bundle = serde_json::from_slice(&bytes).wrap_err("invalid proof bundle JSON")?;
    let report = verify(bundle, combine)?;
    println!("{}", serde_json::to_string(&report)?);
    Ok(())
}
