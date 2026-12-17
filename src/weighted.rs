//! Verify a supplied f - h = sum A_i G_i in the formal BN254 polynomial ring.
//! The equations are part of the input, not inferred from a circuit or solver.

use crate::field::field_modulus;
use acir::{AcirField, FieldElement as F};
use color_eyre::eyre::{Result, WrapErr, ensure};
use num_bigint::BigUint;
use serde::{Deserialize, Serialize};
use std::{
    collections::BTreeMap,
    fs::File,
    io::{self, Read},
    path::Path,
};

mod affine;

const V1: &str = "dovod-weighted-bn254-v1";
const V2: &str = "dovod-weighted-bn254-v2";
const MAX_BYTES: usize = 1 << 20;
const MAX_PRODUCTS: usize = 65_536;
const DENSE_BYTES: usize = 2 << 20;
const DENSE_PRODUCTS: usize = 1 << 21;

#[derive(Deserialize)]
#[serde(untagged)]
enum Coefficient {
    Signed(i64),
    Residue(String),
}

type Terms = Vec<(Coefficient, Vec<u16>)>;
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

fn residue(text: &str, modulus: &BigUint) -> Result<F> {
    ensure!(
        (1..=77).contains(&text.len())
            && (text == "0" || !text.starts_with('0'))
            && text.bytes().all(|c| c.is_ascii_digit()),
        "expected canonical decimal residue"
    );
    let value = text.parse::<BigUint>()?;
    ensure!(&value < modulus, "coefficient outside BN254 scalar field");
    // The range check above rules out reduction of noncanonical encodings.
    Ok(F::from_be_bytes_reduce(&value.to_bytes_be()))
}

fn canonical(
    terms: Terms,
    width: usize,
    modulus: Option<&BigUint>,
    dense: bool,
) -> Result<Polynomial> {
    let mut poly = Polynomial::new();
    for (coefficient, powers) in terms {
        ensure!(powers.len() == width, "expected {width} exponents per term");
        // Includes zero terms. Dense products have at most 255^2 distinct powers.
        ensure!(
            !dense || powers.iter().all(|&e| e <= 127),
            "dense exponent exceeds 127"
        );
        let value = match (modulus, coefficient) {
            (None, Coefficient::Signed(n)) => {
                let value = F::from(n.unsigned_abs());
                if n < 0 { -value } else { value }
            }
            (Some(p), Coefficient::Residue(s)) => residue(&s, p)?,
            (None, _) => color_eyre::eyre::bail!("v1 requires i64 coefficients"),
            (Some(_), _) => color_eyre::eyre::bail!("v2 requires decimal strings"),
        };
        accumulate(
            &mut poly,
            powers.into_iter().map(u32::from).collect(),
            value,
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

fn verify(bundle: Bundle, combine: bool, dense: bool) -> Result<Report> {
    let Bundle {
        schema,
        variables,
        inputs,
        observation,
        generators,
        certificates,
        profiles,
    } = bundle;
    ensure!(schema == V1 || schema == V2, "expected schema {V1} or {V2}");
    let modulus = (schema == V2).then(field_modulus);
    ensure!(
        !dense || (schema == V2 && variables == 2),
        "--dense requires {V2} and two variables"
    );
    let decode = |terms| canonical(terms, variables, modulus.as_ref(), dense);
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
    let observation = decode(observation)?;
    let generators = generators
        .into_iter()
        .map(|terms| {
            let g = decode(terms)?;
            ensure!(!g.is_empty(), "zero generator");
            let scores = degrees(&g, &profiles);
            Ok((g, scores))
        })
        .collect::<Result<Vec<_>>>()?;
    let mut costs = Vec::new();
    let mut joint_indices = Vec::new();
    let mut labels = combine.then(affine::Labels::new);
    let limit = if dense { DENSE_PRODUCTS } else { MAX_PRODUCTS };
    let mut remaining = limit;
    for (index, certificate) in certificates.into_iter().enumerate() {
        ensure!(
            certificate.multipliers.len() == generators.len(),
            "certificate {index}: wrong number of multipliers"
        );
        let h = decode(certificate.h)?;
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
            let a = decode(terms)?;
            if a.is_empty() {
                continue;
            }
            ensure!(
                a.len() <= remaining / g.len(),
                "bundle exceeds {limit} term products"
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
        schema: if modulus.is_some() { V2 } else { V1 },
        verified_identities: costs.len(),
        costs,
        joint_indices,
        affine,
    })
}

pub(crate) fn run(path: &Path, combine: bool, dense: bool) -> Result<()> {
    let input: Box<dyn Read> = if path == Path::new("-") {
        Box::new(io::stdin().lock())
    } else {
        Box::new(File::open(path).wrap_err_with(|| format!("cannot open {}", path.display()))?)
    };
    let mut bytes = Vec::new();
    let limit = if dense { DENSE_BYTES } else { MAX_BYTES };
    input.take((limit + 1) as u64).read_to_end(&mut bytes)?;
    ensure!(bytes.len() <= limit, "proof bundle exceeds {limit} bytes");
    let bundle = serde_json::from_slice(&bytes).wrap_err("invalid proof bundle JSON")?;
    let report = verify(bundle, combine, dense)?;
    println!("{}", serde_json::to_string(&report)?);
    Ok(())
}
