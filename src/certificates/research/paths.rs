//! T005-segment / T010-trace / T014-chord / T017-pebble.
//! Branch prices are maxima of positive affine lines on [0,1].
use super::super::finite::minimum_cover;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

type Line = [u32; 2];
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    paths: Vec<Vec<Line>>,
    scale: u32,
    queries: Vec<u32>,
}

fn indices(mask: usize) -> Vec<usize> {
    (0..16).filter(|i| mask & (1 << i) != 0).collect()
}

// All affine comparisons use shared denominators. The largest products in
// the chord test are below 2^100 with the input limits below.
fn prices(paths: &[Vec<Line>], n: i128, d: i128) -> (i128, usize) {
    let mut best = i128::MAX;
    let mut winners = 0;
    for (i, path) in paths.iter().enumerate() {
        let price = path
            .iter()
            .map(|&[a, b]| i128::from(a) * (d - n) + i128::from(b) * n)
            .max()
            .unwrap();
        if price < best {
            best = price;
            winners = 0;
        }
        if price == best {
            winners |= 1 << i;
        }
    }
    (best, winners)
}

fn gcd(mut x: i128, mut y: i128) -> i128 {
    while y != 0 {
        (x, y) = (y, x % y);
    }
    x
}

// A chord can be violated only if a breakpoint or an endpoint violates it.
// Endpoints give equality. Include even intersections off the envelope.
fn chord(paths: &[Vec<Line>], points: &[(i128, i128)], scale: i128) -> Option<Value> {
    let lines: Vec<_> = paths
        .iter()
        .flatten()
        .map(|&[a, b]| (i128::from(a), i128::from(b)))
        .collect();
    for (i, &(a, b)) in lines.iter().enumerate() {
        for &(c, d) in &lines[..i] {
            let (left, right) = (a - c, b - d);
            if left * right >= 0 {
                continue;
            }
            let n = left.abs();
            let den = n + right.abs();
            let height = prices(paths, n, den).0;
            for (x, &(l, yl)) in points.iter().enumerate() {
                for (y, &(r, yr)) in points.iter().enumerate().skip(x + 1) {
                    let offset = n * scale - l * den;
                    if offset > 0
                        && offset < (r - l) * den
                        && (height * scale - yl * den) * (r - l) > (yr - yl) * offset
                    {
                        let g = gcd(n, den);
                        return Some(json!({"queries":[x,y],"at":[n/g,den/g]}));
                    }
                }
            }
        }
    }
    None
}

fn lower_hull(points: &[(i128, i128)]) -> Vec<usize> {
    let mut hull: Vec<usize> = Vec::new();
    for (i, &(x, y)) in points.iter().enumerate() {
        while let [.., a, b] = hull.as_slice() {
            let (l, u) = points[*a];
            let (r, v) = points[*b];
            if (v - u) * (x - r) < (y - v) * (r - l) {
                break;
            }
            hull.pop();
        }
        hull.push(i);
    }
    hull
}

pub(super) fn evaluate(bytes: &[u8]) -> Result<Value> {
    let Input {
        paths,
        scale,
        queries,
    } = serde_json::from_slice(bytes)?;
    ensure!(
        (1..=16).contains(&paths.len())
            && paths.iter().all(|p| !p.is_empty())
            && paths.iter().map(Vec::len).sum::<usize>() <= 128,
        "expected 1..16 paths with 1..128 edges in total"
    );
    ensure!(
        paths
            .iter()
            .flatten()
            .flatten()
            .all(|a| (1..=1_000_000).contains(a)),
        "invalid affine endpoint"
    );
    ensure!(
        (1..=1_000_000).contains(&scale)
            && (1..=16).contains(&queries.len())
            && queries.iter().all(|&q| q <= scale)
            && queries.windows(2).all(|p| p[0] < p[1]),
        "expected sorted distinct query numerators"
    );
    let scale = i128::from(scale);
    let mut winners = Vec::new();
    let mut points = Vec::new();
    for n in queries {
        let n = i128::from(n);
        let (price, mask) = prices(&paths, n, scale);
        winners.push(mask);
        points.push((n, price));
    }
    let cover = minimum_cover(paths.len(), winners.iter().copied())?.unwrap();
    // Transpose the incidence matrix and complement it: every path must
    // lose at least one chosen query in a conflicting subfamily.
    let losses = (0..paths.len()).map(|i| {
        winners
            .iter()
            .enumerate()
            .fold(0, |m, (j, w)| m | (usize::from(w & (1 << i) == 0) << j))
    });
    let conflict = minimum_cover(winners.len(), losses)?.map(indices);
    let all = winners.iter().fold(usize::MAX, |a, b| a & b);
    let hull = lower_hull(&points);
    let witness = chord(&paths, &points, scale);
    let extremal = if points.len() < 2 {
        None
    } else if witness.is_some() {
        Some(2)
    } else {
        Some(hull.len())
    };
    Ok(json!({
        "scale": scale,
        "points": points,
        "winners": winners.into_iter().map(indices).collect::<Vec<_>>(),
        "cover": indices(cover),
        "minimum_conflict": conflict,
        "joint": indices(all),
        "lower_hull": hull,
        "chord": witness,
        "extremal_across_realizations": extremal,
    }))
}
