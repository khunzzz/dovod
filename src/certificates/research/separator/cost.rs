//! Reviewed extrema, with replayable finite witnesses for the admitted alphabet.
use super::moments::anf;
use color_eyre::eyre::{Result, ensure};
use serde::Deserialize;
use serde_json::{Value, json};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Input {
    variables: usize,
    d: usize,
    limit: usize,
}

fn minimum(n: usize, d: usize, e: usize) -> Option<usize> {
    if 2 * n < d + e + 2 {
        None
    } else if n >= d - 1 {
        Some(1)
    } else {
        Some((n - 2 - e).div_ceil(2 * n - 1 - d - e))
    }
}

fn interpolate(n: usize, f: impl Fn(usize) -> bool) -> Vec<usize> {
    let table = (0..1 << n)
        .filter(|&x| f(x))
        .fold(0, |t, x| t | (1u128 << x));
    anf(table, 1 << n)
}

// T023 §4 and S03 §3. The latter reserves u for the first (possibly empty) block.
fn blocks(n: usize, r: usize, g: usize, e: usize, separate: bool) -> Vec<Vec<usize>> {
    (0..g)
        .map(|i| {
            let end = n - (g - 1 - i) * r;
            let start = if i == 0 {
                2 + e + usize::from(separate)
            } else {
                end - r
            };
            let mask = (1 << end) - (1 << start);
            interpolate(n, |x| {
                let (a, t, u) = (x & 1 != 0, x & 4 != 0, x & 8 != 0);
                let exceptional = if separate {
                    x >> 4 == 0 && u && t != a
                } else {
                    x >> (2 + e) == 0 && (e == 0 || t)
                };
                let indicator = exceptional && ((x & 3 != 0) == (i == 1));
                let nonzero = x & mask != 0;
                let low = if separate && i == 0 {
                    if u { nonzero } else { t }
                } else {
                    nonzero
                };
                low ^ indicator
            })
        })
        .collect()
}

impl Input {
    fn control(
        &self,
        kind: &str,
        budget: usize,
        core: Vec<Vec<usize>>,
        target: Vec<usize>,
    ) -> Result<Value> {
        let input = super::projection::Input {
            variables: self.variables,
            d: self.d as u32,
            budget: budget as u32,
            core,
            target,
        };
        let mut request = serde_json::to_value(&input)?;
        request["mode"] = "projection".into();
        let report = input.evaluate()?;
        ensure!(
            report["target"]["core"] == false
                && report["target"]["peak"] == true
                && (kind != "separation" || report["target"]["long"] == false),
            "constructed control disagrees with rank test"
        );
        Ok(json!({
            "kind": kind,
            "request": request,
            "dimensions": report["dimensions"],
            "target": report["target"]
        }))
    }
    pub fn evaluate(self) -> Result<Value> {
        let (n, d, s) = (self.variables, self.d, self.limit);
        ensure!(
            (2..=7).contains(&n) && (7..=32).contains(&d) && s <= 32,
            "expected n=2..7, d=7..32, limit<=32"
        );
        let p = d.min(2 * n - 2);
        let (price, threshold) = match n {
            2 => (2, 0),
            3 => ((2 + s).min(4), 2),
            _ => (
                if s == 0 {
                    2
                } else {
                    d.min(2 * n - 1 - (n - 3).div_ceil(s))
                },
                (n - 3).div_ceil(2 * n - 1 - p),
            ),
        };
        let (m0, m1) = (minimum(n, d, 0), minimum(n, d, 1));
        let mut controls = vec![];
        for (e, g) in [m0, m1].into_iter().enumerate() {
            if let Some(g) = g {
                let (core, budget, target) = if g == 1 {
                    (vec![(1..1 << (d - 1)).collect()], d + 1, vec![7])
                } else {
                    (
                        blocks(n, 2 * n - 1 - d - e, g, e, false),
                        d + e,
                        vec![if e == 0 { 3 } else { 7 }],
                    )
                };
                controls.push(self.control(
                    if e == 0 { "all" } else { "nonempty" },
                    budget,
                    core,
                    target,
                )?);
            }
        }
        let (l, plus, first) = if d >= 2 * n - 3 {
            (None, None, None)
        } else if n >= d - 1 {
            // ES03, not the refuted S03 §5: uw, not auw.
            let row = (0..1 << (d - 1))
                .filter(|m| ![0, 12, 13, 48].contains(m))
                .collect();
            controls.push(self.control("separation", d + 2, vec![row], vec![7, 19, 23, 51])?);
            (Some(1), Some(2), Some(d + 2))
        } else {
            let r = 2 * n - 2 - d;
            let g = (n - 3).div_ceil(r);
            controls.push(self.control(
                "separation",
                d + 1,
                blocks(n, r, g, 1, true),
                vec![7, 11],
            )?);
            (Some(g), Some(g), Some(d + 1))
        };
        Ok(json!({
            "mode": "cost",
            "variables": n,
            "d": d,
            "limit": s,
            "m0": m0,
            "m1": m1,
            "l": l,
            "l_plus": plus,
            "first_budget": first,
            "local_price": price,
            "s_star": threshold,
            "controls": controls
        }))
    }
}
