//! Small exact conflict models. No implicit field equations outside the cube model.
mod cube;
mod orbits;
mod p16;
mod plane;
mod rectangle;
mod signatures;
#[cfg(test)]
mod tests;
mod transfer;
mod width;
mod window;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
enum Request {
    P16(p16::Request),
    Signatures(signatures::Input),
    Orbits(orbits::Input),
    Rectangle(rectangle::Input),
    Shadow {
        bits: u8,
        points: Vec<usize>,
        reflection: usize,
    },
    Transfer {
        sides: Vec<u16>,
        growth: Vec<u16>,
        profiles: Vec<transfer::Profile>,
    },
    Plane {
        q: usize,
        rows: u32,
        solutions: Option<u32>,
    },
    Chain {
        length: usize,
    },
    Family {
        bits: u8,
        family: cube::Family,
    },
    Cube {
        bits: u8,
        row: Vec<usize>,
        rhs: Vec<usize>,
        weights: Vec<Vec<u32>>,
    },
    P15 {
        q: u32,
        k: u32,
        #[serde(default)]
        reference: usize,
    },
    Width {
        sides: Vec<u16>,
        #[serde(default)]
        points: Vec<Vec<u16>>,
    },
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    ensure!(bytes.len() <= 65_536, "conflict: input exceeds 65536 bytes");
    match serde_json::from_slice(bytes)? {
        Request::P16(x) => x.evaluate(),
        Request::Signatures(x) => x.evaluate(),
        Request::Orbits(x) => x.evaluate(),
        Request::Rectangle(x) => x.evaluate(),
        Request::Shadow {
            bits,
            points,
            reflection,
        } => cube::shadow(bits, &points, reflection),
        Request::Transfer {
            sides,
            growth,
            profiles,
        } => transfer::count(&sides, &growth, &profiles),
        Request::Plane { q, rows, solutions } => plane::field(q, rows, solutions),
        Request::Chain { length } => plane::chain(length),
        Request::Family { bits, family } => cube::generate(bits, family),
        Request::Cube {
            bits,
            row,
            rhs,
            weights,
        } => cube::check(bits, row, rhs, weights),
        Request::P15 { q, k, reference } => window::construct(q, k, reference),
        Request::Width { sides, points } => width::product(&sides, &points),
    }
}
fn gcd(mut a: i128, mut b: i128) -> i128 {
    while b != 0 {
        (a, b) = (b, a % b);
    }
    a
}
