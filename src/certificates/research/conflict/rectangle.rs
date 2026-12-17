//! Direct evaluation on distinct nodes in F_p; charge *formal* degrees first.
use super::{Deserialize, Result, Value, ensure, json};
use std::collections::BTreeSet;

type Poly = Vec<(u16, Vec<u16>)>;
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    prime: u16,
    axes: Vec<Vec<u16>>,
    rows: Vec<Poly>,
    rhs: Poly,
    profiles: Vec<Profile>,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Profile {
    weight: Vec<u32>,
    budget: Option<u64>,
}
fn price(e: &[u16], w: &[u32]) -> u64 {
    e.iter()
        .zip(w)
        .map(|(&a, &b)| u64::from(a) * u64::from(b))
        .sum()
}
fn degree(row: &Poly, w: &[u32]) -> u64 {
    row.iter()
        .map(|(_, e)| price(e, w))
        .max()
        .unwrap_or_default()
}
fn power(mut x: u16, mut e: u16, p: u16) -> u16 {
    let mut a = 1;
    while e != 0 {
        if e % 2 == 1 {
            a = a * x % p;
        }
        x = x * x % p;
        e >>= 1;
    }
    a
}
fn monomial(e: &[u16], point: &[u16], p: u16) -> u16 {
    e.iter()
        .zip(point)
        .fold(1, |v, (&a, &x)| v * power(x, a, p) % p)
}
fn values(row: &Poly, points: &[Vec<u16>], p: u16) -> Vec<u16> {
    points
        .iter()
        .map(|x| {
            row.iter()
                .fold(0, |a, (c, e)| (a + c * monomial(e, x, p)) % p)
        })
        .collect()
}
struct Column {
    row: usize,
    exponent: Vec<u16>,
    values: Vec<u16>,
    blocked: u32,
}

impl Input {
    pub(super) fn evaluate(self) -> Result<Value> {
        let p = self.prime;
        let d = self.axes.len();
        ensure!(
            (2..=97).contains(&p) && (2..p).all(|x| !p.is_multiple_of(x)),
            "expected a prime <=97"
        );
        ensure!(
            (1..=8).contains(&d)
                && (1..=4).contains(&self.rows.len())
                && (1..=16).contains(&self.profiles.len()),
            "expected 1..8 axes, 1..4 rows, 1..16 profiles"
        );
        let mut size = 1;
        for axis in &self.axes {
            ensure!(
                !axis.is_empty()
                    && axis.iter().all(|&x| x < p)
                    && axis.iter().collect::<BTreeSet<_>>().len() == axis.len(),
                "expected distinct field nodes"
            );
            size *= axis.len();
            ensure!(size <= 64, "grid too large");
        }
        ensure!(
            self.profiles.iter().all(|w| w.weight.len() == d),
            "weight dimension mismatch"
        );
        ensure!(self.rows.iter().all(|g| !g.is_empty()), "empty row");
        for poly in self.rows.iter().chain([&self.rhs]) {
            let mut seen = BTreeSet::new();
            ensure!(
                poly.iter()
                    .all(|(c, e)| *c > 0 && *c < p && e.len() == d && seen.insert(e)),
                "expected distinct monomials with nonzero residues"
            );
        }
        let exponents: Vec<Vec<_>> = (0..size)
            .map(|mut i| {
                self.axes
                    .iter()
                    .map(|axis| {
                        let x = i % axis.len();
                        i /= axis.len();
                        x as u16
                    })
                    .collect()
            })
            .collect();
        let points: Vec<Vec<_>> = exponents
            .iter()
            .map(|e| {
                e.iter()
                    .zip(&self.axes)
                    .map(|(&a, axis)| axis[a as usize])
                    .collect()
            })
            .collect();
        let f = values(&self.rhs, &points, p);
        let rows: Vec<_> = self.rows.iter().map(|g| values(g, &points, p)).collect();
        let mut private = vec![None; rows.len()];
        let mut common_zeros = 0;
        let mut unrestricted = true;
        for (j, &value) in f.iter().enumerate() {
            let active: Vec<_> = (0..rows.len()).filter(|&r| rows[r][j] != 0).collect();
            if active.is_empty() {
                common_zeros += 1;
                unrestricted &= value == 0;
            }
            if let [r] = active[..]
                && value != 0
            {
                private[r] = Some(&points[j]);
            }
        }
        let mut short = 0u32;
        let mut budgets = Vec::new();
        for (i, w) in self.profiles.iter().enumerate() {
            let df = degree(&self.rhs, &w.weight);
            let b = w.budget.unwrap_or(df);
            if df > b {
                short |= 1 << i;
            }
            budgets.push(b);
        }
        let mut cols = Vec::new();
        for (r, row) in self.rows.iter().enumerate() {
            let costs: Vec<_> = self
                .profiles
                .iter()
                .map(|w| degree(row, &w.weight))
                .collect();
            for e in &exponents {
                let mut blocked = 0;
                for (i, w) in self.profiles.iter().enumerate() {
                    if costs[i] + price(e, &w.weight) > budgets[i] {
                        blocked |= 1 << i;
                    }
                }
                let values = points
                    .iter()
                    .zip(&rows[r])
                    .map(|(x, y)| monomial(e, x, p) * y % p)
                    .collect();
                cols.push(Column {
                    row: r,
                    exponent: e.clone(),
                    values,
                    blocked,
                });
            }
        }
        let query = |omit: u32| {
            if short & !omit != 0 {
                let indices: Vec<_> = (0..self.profiles.len())
                    .filter(|i| short & !omit & (1 << i) != 0)
                    .collect();
                return json!({"compatible":false,"underpriced":indices});
            }
            let allowed: Vec<_> = cols.iter().filter(|c| c.blocked & !omit == 0).collect();
            solve(p, &f, &allowed, rows.len())
        };
        let full = query(0);
        let deletions: Vec<_> = (0..self.profiles.len()).map(|i| query(1 << i)).collect();
        let minimal = unrestricted
            && full["compatible"] == false
            && deletions.iter().all(|x| x["compatible"] == true);
        Ok(json!({
            "kind": "rectangle",
            "prime": p,
            "points": points,
            "budgets": budgets,
            "common_zeros": common_zeros,
            "private_points": private,
            "essential": unrestricted&&common_zeros>0&&private.iter().all(Option::is_some),
            "unrestricted": unrestricted,
            "full": full,
            "deletions": deletions,
            "minimal_conflict": minimal
        }))
    }
}

// Row-reduce [columns | F | identity]. A contradictory row gives a
// separating functional in point coordinates; otherwise set free terms to 0.
fn solve(p: u16, f: &[u16], cols: &[&Column], rows: usize) -> Value {
    let n = f.len();
    let m = cols.len();
    let mut mat = Vec::new();
    for (j, &y) in f.iter().enumerate() {
        let mut line: Vec<_> = cols.iter().map(|c| c.values[j]).collect();
        line.push(y);
        line.resize(m + 1 + n, 0);
        line[m + 1 + j] = 1;
        mat.push(line);
    }
    let mut pivots = Vec::new();
    for j in 0..m {
        let r = pivots.len();
        let Some(idx) = (r..n).find(|&i| mat[i][j] != 0) else {
            continue;
        };
        mat.swap(idx, r);
        let inv = power(mat[r][j], p - 2, p);
        for x in &mut mat[r][j..] {
            *x = *x * inv % p;
        }
        let line = mat[r].clone();
        for (i, row) in mat.iter_mut().enumerate() {
            let c = row[j];
            if i == r || c == 0 {
                continue;
            }
            for (x, y) in row[j..].iter_mut().zip(&line[j..]) {
                *x = (*x + p * p - c * y) % p;
            }
        }
        pivots.push(j);
    }
    let rank = pivots.len();
    if let Some(bad) = mat[rank..].iter().find(|row| row[m] != 0) {
        let inv = power(bad[m], p - 2, p);
        let separator: Vec<_> = bad[m + 1..].iter().map(|x| x * inv % p).collect();
        return json!({"compatible":false,"rank":rank,"separator":separator});
    }
    let mut multipliers = vec![Poly::new(); rows];
    for (i, &j) in pivots.iter().enumerate() {
        if mat[i][m] != 0 {
            multipliers[cols[j].row].push((mat[i][m], cols[j].exponent.clone()));
        }
    }
    json!({"compatible":true,"rank":rank,"multipliers":multipliers})
}
