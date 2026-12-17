//! P16: finite-field window, symbolic integer checks only. No field nodes or ACIR.
mod parameters;
use super::{Result, Value, ensure, gcd, json};
use num_bigint::BigInt;
use parameters::Window;
use serde::{Deserialize, Deserializer};

type Triple = [u64; 3];

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub(super) struct Request {
    q: u64,
    #[serde(default, deserialize_with = "explicit_m")]
    m: Option<u64>,
    #[serde(default)]
    reference: usize,
}
fn explicit_m<'de, D: Deserializer<'de>>(d: D) -> Result<Option<u64>, D::Error> {
    u64::deserialize(d).map(Some)
}

#[derive(Clone, Copy)]
struct Cut {
    v: u64,
    a: u64,
    e: Triple,
}
impl Window {
    fn cuts(&self) -> Result<Vec<Cut>> {
        let mut cuts = Vec::new();
        for v in self.first()..=self.n {
            for a in 1..=self.a_max {
                if gcd(v.into(), a.into()) != 1 {
                    continue;
                }
                let e = [self.l * v * a - a * a, v * (v - a), self.beta() - v * v];
                ensure!(
                    e[0] > 0
                        && e[0] < self.q
                        && e[1] > 1
                        && e[1] <= self.height()
                        && e[2] <= self.height(),
                    "P16: corner outside box"
                );
                cuts.push(Cut { v, a, e });
            }
        }
        Ok(cuts)
    }
}

// Clear 10 q² v². Prices include an additional factor q and exceed u128.
fn weights(w: &Window, cut: Cut) -> [BigInt; 3] {
    let Cut { v, a, .. } = cut;
    let scale = BigInt::from(w.q) * w.q * 10u32;
    let y = &scale * (w.l * v * v - 2 * a * v);
    let z = &y + &scale * (a * a) - v * v;
    [scale * (v * v), y, z]
}
fn dot(weights: &[BigInt; 3], point: Triple) -> BigInt {
    weights.iter().zip(point).map(|(w, x)| w * x).sum()
}

impl Request {
    pub(super) fn evaluate(self) -> Result<Value> {
        let w = Window::new(self.q, self.m)?;
        let schedule = w.schedule()?;
        let cuts = w.cuts()?;
        ensure!(
            self.reference < cuts.len(),
            "P16: reference outside profile list"
        );
        let r = cuts[self.reference];
        let top = [w.q - 1; 3];
        let c = [0, 0, w.beta()];
        let g = c.map(|x| w.q - 1 - x);
        // For any distinct reduced slopes the determinant has magnitude >= 1.
        // N^4 < 10q² separates all diagonal and off-diagonal signs in (1).
        let scale = 10 * u128::from(w.q).pow(2);
        let n2 = u128::from(w.n).pow(2);
        ensure!(
            n2 * (n2 + u128::from(w.q - 1)) < scale,
            "P16: insufficient slope separation"
        );
        // Check one complete deletion against all original prices, without
        // expanding the n by n matrix. Compute both sides of (1) separately.
        let mut passed = 0;
        let d = [r.e[0], r.e[1] - 1, r.e[2]];
        for (j, &t) in cuts.iter().enumerate() {
            let weight = weights(&w, t);
            let [x, y, z] = &weight;
            ensure!(x <= y && y < z && y * 2u32 > *z, "P16: invalid normal");
            let budget = dot(&weight, c);
            let corner = dot(&weight, r.e);
            let det = (r.a * t.v).abs_diff(t.a * r.v);
            let delta = BigInt::from(t.v * t.v) * (r.v * r.v) - BigInt::from(scale) * (det * det);
            ensure!(
                &corner - &budget == delta && &budget - dot(&weight, d) < z * (w.m - 1),
                "P16: invalid moment or determinant"
            );
            let excess = dot(&weight, g) + (&budget).max(&corner) - dot(&weight, top);
            if j == self.reference {
                ensure!(
                    delta > BigInt::from(0) && delta < *x && excess == delta,
                    "P16: missing private excess"
                );
            } else {
                ensure!(
                    delta < BigInt::from(0) && excess == BigInt::from(0),
                    "P16: excess on remaining profile"
                );
                passed += 1;
            }
        }
        let weight = weights(&w, r);
        let price = dot(&weight, top);
        let product = dot(&weight, g) + dot(&weight, r.e);
        // §7: a=1 gives strictly monotone coordinates on all three axes;
        // at most two slopes are endpoints of the entire list.
        let levels = w.n - w.first() + 1 - 2;
        Ok(json!({
            "model":"finite_field_symbolic", "field":{"prime":w.prime,"extension":w.extension},
            "q":w.q,"window_n":w.n,"m":w.m,"max_m":w.max_m,"l":w.l,"a_max":w.a_max,
            "n":cuts.len(),"box_max":[w.q-1,w.height(),w.height()],"c":c,"g":g,"t":top,
            "schedule":schedule,"levels_lower_bound":levels,
            "reference":{"index":self.reference,"v":r.v,"a":r.a,"e":r.e,"d":d,
                "scaled_weights":weight.each_ref().map(ToString::to_string),
                "denominator":weight[0].to_string(),"price":price.to_string(),
                "product_price":product.to_string(),"excess":(product-price).to_string(),
                "other_profiles_passed":passed}
        }))
    }
}
