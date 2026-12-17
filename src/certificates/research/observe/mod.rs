//! Finite table observations. The caller explicitly supplies a complete model.
mod composition;
mod relation;
mod spectrum;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::Value;

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Input {
    Fold {
        key: (u8, u8, bool),
    },
    Linear {
        prime: usize,
        width: usize,
        layers: Vec<Vec<Vec<usize>>>,
    },
    Chain {
        prime: usize,
        steps: Vec<[usize; 3]>,
    },
    Power {
        prime: usize,
        exponent: usize,
        #[serde(default, deserialize_with = "parse_rows")]
        certificate: Option<Vec<[usize; 3]>>,
    },
    Shear {
        prime: usize,
        values: Vec<usize>,
    },
}

fn parse_rows<'de, D: serde::Deserializer<'de>>(d: D) -> Result<Option<Vec<[usize; 3]>>, D::Error> {
    Vec::deserialize(d).map(Some)
}

fn prime(p: usize) -> Result<()> {
    ensure!(
        (2..=127).contains(&p) && (2..p).all(|i| !p.is_multiple_of(i)),
        "expected prime in 2..=127"
    );
    Ok(())
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    match serde_json::from_slice(bytes)? {
        Input::Fold { key } => Ok(composition::fold(key)),
        Input::Chain { prime, steps } => composition::chain(prime, &steps),
        Input::Linear {
            prime,
            width,
            layers,
        } => relation::linear(prime, width, &layers),
        Input::Power {
            prime,
            exponent,
            certificate,
        } => spectrum::power(prime, exponent, certificate),
        Input::Shear { prime, values } => spectrum::shear(prime, &values),
    }
}
