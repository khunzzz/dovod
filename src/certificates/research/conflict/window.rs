//! P15 §§3–7: symbolic Newton cuts, not a numerical approximation of complex roots.
use super::{Result, Value, ensure, json};
use std::collections::BTreeSet;

type Triple = [i128; 3];
fn dot(a: Triple, b: Triple) -> i128 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}
struct Cut {
    u: i128,
    v: i128,
    e: Triple,
    w: Triple,
}

pub(super) fn construct(q: u32, k: u32, reference: usize) -> Result<Value> {
    ensure!(
        (10_000_000..=1_000_000_000).contains(&q),
        "P15: 10000000 <= q <= 1000000000"
    );
    let n = i128::from((q / 1000).isqrt());
    let (q, k) = (i128::from(q), i128::from(k));
    ensure!(k >= 1 && 2 * k <= n, "P15: 1 <= k <= N/2");
    let a_max = n.isqrt() / 10;
    let square = n * n;
    let (height, l, h) = (12 * square, 8 * square, 9 * a_max * a_max);
    let c = [0, square, 4 * square];
    let top = [q - 1; 3];
    let g = c.map(|x| q - 1 - x);
    ensure!(
        height + 1 + n < q && h + 1 < n - k && 27 * a_max < 2 * n,
        "window too narrow"
    );
    let mut heights = BTreeSet::from([0, c[2], height + 1]);
    let mut cuts = Vec::new();
    let start = (n + 1) / 2;
    for v in start..=n {
        for a in 1..=a_max {
            if super::gcd(a, v) != 1 {
                continue;
            }
            let u = v - a;
            let e = [2 * u * v, square - u * u, 4 * square - v * v];
            let w = [l * u * v + 1, l * v * v, l * u * u];
            ensure!(
                3 * u >= n
                    && v <= 2 * u
                    && w[2] <= w[0]
                    && w[0] <= w[1]
                    && dot(w, c) <= l * w[2]
                    && e.iter().all(|x| (0..=height).contains(x)),
                "invalid Newton cut"
            );
            heights.insert(e[2]);
            cuts.push(Cut { u, v, e, w });
        }
    }
    ensure!(reference < cuts.len(), "reference outside profile list");
    let heights: Vec<_> = heights.into_iter().collect();
    let gap = heights.windows(2).map(|p| p[1] - p[0]).min().unwrap_or(0);
    ensure!(gap > n, "insufficient degree for interpolation");
    // Each deleted profile has two corners c and e. Check every remaining
    // formal price, the determinant identity and (1) without normalization.
    let ratio = |p: &&Cut, t: &&Cut| (p.v * t.u).cmp(&(t.v * p.u));
    let lo = cuts.iter().min_by(ratio).expect("nonempty window");
    let hi = cuts.iter().max_by(ratio).expect("nonempty window");
    let mut profiles = Vec::new();
    let mut levels: [BTreeSet<i128>; 3] = Default::default();
    for (i, p) in cuts.iter().enumerate() {
        let mut deficit = None;
        for (j, t) in cuts.iter().enumerate() {
            let det = t.v * p.u - t.u * p.v;
            let delta = dot(t.w, p.e) - dot(t.w, c);
            ensure!(
                delta == p.e[0] - l * det * det && delta >= -h * t.w[2],
                "moment window violated"
            );
            let excess = dot(t.w, g) + dot(t.w, c).max(dot(t.w, p.e)) - dot(t.w, top);
            if i == j {
                ensure!(
                    delta > 0 && delta < t.w[2] && excess == delta,
                    "not a private corner"
                );
            } else {
                ensure!(delta < 0 && excess == 0, "deletion exceeds exact price");
                // S04 (6), clearing denominators, |t'|=1.
                if p.u * lo.v != p.v * lo.u && p.u * hi.v != p.v * hi.u {
                    let a = if det < 0 { hi } else { lo };
                    let lhs = ((a.v * t.u).pow(2) - (t.v * a.u).pow(2)).abs();
                    ensure!(
                        lhs > (p.u * a.v - a.u * p.v).pow(2),
                        "S04 tie inequality fails"
                    );
                }
                if j == reference {
                    deficit = Some([-delta, t.w[1]]);
                }
            }
            ensure!(
                (0..3).all(|d| t.w[d] * p.e[d] <= dot(t.w, c)),
                "prefix overflow"
            );
        }
        if p.v == p.u + 1 && p.v > start && p.v < n {
            for (axis, set) in levels.iter_mut().enumerate() {
                set.insert(p.e[axis]);
            }
        }
        profiles.push(json!({
            "u": p.u,
            "v": p.v,
            "weight": p.w,
            "exponent": p.e,
            "budget": dot(p.w,c).to_string(),
            "price": dot(p.w,top).to_string(),
            "own_excess": p.e[0],
            "deficit": deficit
        }));
    }
    let bound = n / 2 - 1;
    ensure!(
        levels.iter().all(|s| s.len() as i128 == bound),
        "repeated interior levels"
    );
    // §6: at d staircase poles there are at most k-1-d corrupted extra
    // nodes. Both uncorrupted sets have >d nodes, forcing incompatible constants.
    for d in 0..k {
        let bad = k - 1 - d;
        ensure!(n - k - bad > d && k - bad > d, "pole bound fails");
    }
    Ok(json!({
        "kind": "p15",
        "model": "complex_symbolic",
        "interpolation": interpolation(n as usize,k as usize)?,
        "q": q,
        "window_n": n,
        "a_max": a_max,
        "h": h,
        "height": height,
        "n": cuts.len(),
        "s_star": k,
        "common": c,
        "row_corner": g,
        "top": top,
        "ordinary": n-k,
        "special": k,
        "heights": heights,
        "min_height_gap": gap,
        "reference": reference,
        "profiles": profiles,
        "s04": {"status":"symbolic_bound",
        "levels_lower_bound": bound,
        "interior_levels": levels}
    }))
}
// On T=0..N-1, B is the indicator of the last k nodes. The prescribed
// block ratios 1+B and 1-B/2 are reciprocal on T. Compute B in the
// binomial basis by forward differences, then check by the inverse transform.
fn interpolation(n: usize, k: usize) -> Result<Value> {
    use num_bigint::BigInt;
    let start = n - k;
    let mut differences: Vec<_> = (0..n).map(|j| BigInt::from(u8::from(j >= start))).collect();
    let mut coefficients = Vec::new();
    for m in (1..=n).rev() {
        coefficients.push(differences[0].clone());
        for j in 1..m {
            differences[j - 1] = &differences[j] - &differences[j - 1];
        }
    }
    let tail: Vec<_> = coefficients[start..]
        .iter()
        .map(ToString::to_string)
        .collect();
    for j in 0..n {
        ensure!(
            coefficients[0] == BigInt::from(u8::from(j >= start)),
            "interpolation mismatch"
        );
        for r in 1..n - j {
            coefficients[r - 1] = &coefficients[r - 1] + &coefficients[r];
        }
    }
    Ok(json!({"start":start,"binomial_tail":tail}))
}
