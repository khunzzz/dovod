//! Exact parameters for the finite-field window (P16 §§1–3).
use color_eyre::eyre::{Result, ensure};
use serde_json::{Value, json};

pub(super) struct Window {
    pub q: u64,
    pub n: u64,
    pub m: u64,
    pub max_m: u64,
    pub l: u64,
    pub a_max: u64,
    pub prime: u64,
    pub extension: u32,
}

// Smallest divisor is prime. A prime itself needs at most 2^20 trials.
fn field(q: u64) -> Result<(u64, u32)> {
    ensure!((2..=1 << 40).contains(&q), "P16: expected 2 <= q <= 2^40");
    let p = (2..=q.isqrt()).find(|d| q.is_multiple_of(*d)).unwrap_or(q);
    let (mut rest, mut degree) = (q, 0);
    while rest.is_multiple_of(p) {
        rest /= p;
        degree += 1;
    }
    ensure!(rest == 1, "P16: q must be a prime power");
    Ok((p, degree))
}

const SCALE: u128 = 1 << 76;
// ln((1+x)/(1-x)) for x=a/b in [0,1/3]. Track a lower bound in
// units of 1/SCALE. Flooring each successive power loses < 1.5 units
// including propagated error. Each doubled term loses < 6 units; the
// remaining tail is <= 2*SCALE/(65*3^65*(1-1/9)) < 1 unit.
fn log_series(a: u128, b: u128) -> u128 {
    let mut power = SCALE * a / b;
    let mut sum = 0;
    for j in 0..32 {
        sum += 2 * (power / (2 * j + 1));
        power = power * a / b;
        power = power * a / b;
    }
    sum
}

fn m_limit(q: u64, n: u64) -> Result<u64> {
    let k = u128::from(q.ilog2());
    let base = 1u128 << k;
    let q = u128::from(q);
    let lower = k * log_series(1, 3) + log_series(q - base, q + base);
    let upper = lower + (k + 1) * (32 * 6 + 1);
    let floor = |log| u128::from(n) * SCALE / (10u128 * log);
    ensure!(
        floor(lower) == floor(upper),
        "P16: ambiguous logarithmic bound"
    );
    Ok(u64::try_from(floor(upper))?)
}

impl Window {
    pub fn new(q: u64, requested: Option<u64>) -> Result<Self> {
        let (prime, extension) = field(q)?;
        let n = (q / 1000).isqrt();
        let max_m = m_limit(q, n)?;
        let m = requested.unwrap_or(max_m);
        ensure!(
            (4..=max_m).contains(&m),
            "P16: require 4 <= m <= {max_m} for this q"
        );
        let l = (1u64..).find(|v| v.pow(3) * m >= n * n).unwrap();
        let a_max = n / (10 * l);
        ensure!(a_max > 0 && l >= 3, "P16: empty slope window");
        // (2) uniformly, including m=4: 1+8A²/L < m-1.
        ensure!(
            8 * a_max * a_max < (m - 2) * l,
            "P16: moment window too wide"
        );
        Ok(Self {
            q,
            n,
            m,
            max_m,
            l,
            a_max,
            prime,
            extension,
        })
    }
    pub fn height(&self) -> u64 {
        12 * self.n * self.n
    }
    pub fn beta(&self) -> u64 {
        4 * self.n * self.n
    }
    pub fn first(&self) -> u64 {
        self.n.div_ceil(2)
    }

    /// Every v occurs for a=1. Equal heights share one prefix. Split gaps
    /// into blocks of length N, adding the remainder to the last block.
    pub fn schedule(&self) -> Result<Value> {
        let n = self.n;
        let end = self.height() + 1;
        let spent = self.max_m + end;
        ensure!(
            50 * spent <= self.q && end + 2 < self.q,
            "P16: insufficient field nodes"
        );
        let remaining = self.q - spent;
        let sqrt = self.q.isqrt();
        let ceil_root = sqrt + u64::from(sqrt * sqrt != self.q);
        let phi_bound = (self.max_m - 1) * ceil_root + spent;
        // P12R §6: sufficient inequalities on every remaining set and d.
        // 8d²/(b-4d) <= d/10 exactly when b >= 84d.
        ensure!(
            20 * phi_bound <= remaining && 84 * (2 * n - 1) <= remaining,
            "P16: field block estimates not established"
        );
        let levels = (self.first()..=n)
            .rev()
            .map(|v| self.beta() - v * v)
            .chain([end]);
        let (mut prev, mut count, mut min_gap, mut largest) = (0, 0, u64::MAX, 0);
        for z in levels {
            let gap = z - prev;
            ensure!(gap >= n, "P16: short prefix gap");
            min_gap = min_gap.min(gap);
            count += gap / n;
            largest = largest.max(n + gap % n);
            prev = z;
        }
        Ok(json!({
            "basis":"p12r_block_bounds", "nodes_materialized":false,
            "prefixes":n-self.first()+2, "blocks":count, "total_length":prev,
            "min_gap":min_gap, "largest_block":largest, "reserved_stars":self.max_m,
            "remaining_lower_bound":remaining, "character_sum_upper_bound":phi_bound
        }))
    }
}
