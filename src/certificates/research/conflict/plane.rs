//! Primitive steps for T009, T010, T011; exact boundary cases of T013.
use super::{Result, Value, ensure, gcd, json};
type Pair = [usize; 2];
fn dot(p: Pair, w: Pair) -> usize {
    p[0] * w[0] + p[1] * w[1]
}
fn primitive(a: usize, b: usize) -> bool {
    gcd(a as i128, b as i128) == 1
}

// Between adjacent slopes use the mediant, including the two sentinels.
fn polygon(mut steps: Vec<Pair>, factor: usize) -> (Vec<Pair>, Vec<Pair>) {
    steps.sort_by(|a, b| (a[1] * b[0]).cmp(&(a[0] * b[1])));
    let mut point = [0, factor * steps.iter().map(|s| s[1]).sum::<usize>()];
    let mut previous = [1, 0];
    let mut vertices = Vec::new();
    let mut weights = Vec::new();
    for [x, y] in steps.into_iter().chain([[0, 1]]) {
        vertices.push(point);
        weights.push([previous[1] + y, previous[0] + x]);
        if x == 0 {
            break;
        }
        point[0] += factor * x;
        point[1] -= factor * y;
        previous = [x, y];
    }
    (vertices, weights)
}

pub(super) fn chain(length: usize) -> Result<Value> {
    ensure!((3..=256).contains(&length), "chain length must be 3..256");
    let mut steps = Vec::new();
    let mut h = 1;
    while steps.len() < length - 1 {
        for a in 1..=h {
            if primitive(a, h) {
                steps.push([a, h]);
                if a != h {
                    steps.push([h, a]);
                }
            }
        }
        h += 1;
    }
    steps.truncate(length - 1);
    let c = steps.iter().map(|s| s[0].max(s[1])).sum::<usize>();
    let (vertices, weights) = polygon(steps, 2);
    let corner = [vertices[length - 1][0], vertices[0][1]];
    let reflected: Vec<_> = vertices
        .iter()
        .map(|p| [corner[0] - p[0], corner[1] - p[1]])
        .collect();
    let midpoints: Vec<_> = vertices
        .windows(2)
        .map(|w| [(w[0][0] + w[1][0]) / 2, (w[0][1] + w[1][1]) / 2])
        .collect();
    let mut budgets = Vec::new();
    for (i, &w) in weights.iter().enumerate() {
        let m = midpoints
            .iter()
            .map(|&p| dot(p, w))
            .max()
            .unwrap_or_default();
        ensure!(
            vertices.iter().enumerate().all(|(j, &p)| if i == j {
                dot(p, w) == m + 1
            } else {
                dot(p, w) < m
            }),
            "unexpected gap in chain"
        );
        let b9 = reflected
            .iter()
            .map(|&p| dot(p, w))
            .max()
            .unwrap_or_default();
        let b10 = dot([corner[0] + 2, corner[1] + 2], w);
        ensure!(b9 + m >= dot(corner, w), "corner dominates midpoint");
        budgets.push(json!({"multiplier":m,"t009":b9+m,"t010":b10+m}));
    }
    Ok(json!({
        "kind": "chain",
        "c": c,
        "vertices": vertices,
        "midpoints": midpoints,
        "weights": weights,
        "budgets": budgets,
        "slack": 1,
        "t009_g3": reflected,
        "corner": corner
    }))
}

fn prime_power(q: usize) -> bool {
    let mut remaining = q;
    for p in 2..=q {
        if q.is_multiple_of(p) {
            while remaining.is_multiple_of(p) {
                remaining /= p;
            }
            return remaining == 1;
        }
    }
    false
}

pub(super) fn field(q: usize, rows: u32, solutions: Option<u32>) -> Result<Value> {
    ensure!(
        (2..=64).contains(&q) && prime_power(q) && rows > 0,
        "expected prime power 2..64 and positive rows"
    );
    let k = u64::from(rows);
    let mut essential = None;
    if let Some(r) = solutions {
        let size = q as u64 * q as u64;
        ensure!(
            r != 0 && u64::from(r) + k <= size,
            "impossible point reservation"
        );
        essential = match size - u64::from(r) - k {
            0 => Some(1),
            1 => Some(k + k.min((q as u64 - 1).pow(2))),
            _ => None,
        };
    }
    // T011 §5: two-resource 0/1 knapsack. Descending capacities prevent reuse.
    let mut dp = vec![vec![Vec::<Pair>::new(); q]; q];
    for x in 1..q {
        for y in 1..q {
            if primitive(x, y) {
                for a in (x..q).rev() {
                    for b in (y..q).rev() {
                        if dp[a - x][b - y].len() >= dp[a][b].len() {
                            let mut path = dp[a - x][b - y].clone();
                            path.push([x, y]);
                            dp[a][b] = path;
                        }
                    }
                }
            }
        }
    }
    let steps = std::mem::take(&mut dp[q - 1][q - 1]);
    let (vertices, weights) = polygon(steps, 1);
    for (i, &w) in weights.iter().enumerate() {
        ensure!(
            vertices
                .iter()
                .enumerate()
                .all(|(j, &p)| i == j || dot(p, w) < dot(vertices[i], w)),
            "non-exposed vertex"
        );
    }
    Ok(json!({
        "kind": "plane",
        "q": q,
        "rows": rows,
        "h2": vertices.len(),
        "field_max": k*vertices.len() as u64,
        "essential_max": essential,
        "vertices": vertices,
        "weights": weights
    }))
}
