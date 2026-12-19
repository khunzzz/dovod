//! Conditional integer consequences only. No existence test or field transfer.
use color_eyre::eyre::{Result, ensure};
use serde_json::{Value, json};

pub(super) fn profiles(blocks: u32, q: u64) -> Result<Value> {
    ensure!(
        blocks > 0 && (2..=1 << 48).contains(&q),
        "need positive blocks and 2 <= q <= 2^48"
    );
    // P55C §2: ceil(9 sqrt(q)/20), ceil(q^(1/8)) without rounding.
    let v_min = (81 * q - 1).isqrt() / 20 + 1;
    let v_max = q.isqrt() / 2;
    let l = (q - 1).isqrt().isqrt().isqrt() + 1;
    let a_max = v_max / (100 * l);
    ensure!(a_max > 0, "empty index set");
    // Count pairs with exact gcd g by subtracting strict multiples, largest first.
    let mut exact = vec![0; a_max as usize + 1];
    for g in (1..=a_max).rev() {
        let pairs = (a_max / g) * (v_max / g - (v_min - 1) / g);
        let larger = (2 * g..=a_max)
            .step_by(g as usize)
            .map(|i| exact[i as usize])
            .sum::<u64>();
        exact[g as usize] = pairs - larger;
    }
    Ok(
        json!({"model":"parameter_checks_only","PR40A":{"answers":3,"linear_return":2*u64::from(blocks)+5},"P55C":{"v_min":v_min,"v_max":v_max,"a_max":a_max,"indices":exact[1],"prime_power_checked":false}}),
    )
}

pub(super) fn bounds(n: u64, k: u64, s: u64, d: u64) -> Result<Value> {
    // N is already floor(sqrt(q/1000)). Cap keeps all reported values in u64.
    ensure!((100..=100_000_000).contains(&n), "N outside 100..100000000");
    ensure!(
        (1..=n / 2).contains(&k) && (1..=n / 100).contains(&s),
        "invalid k or s"
    );
    ensure!(
        d <= 2 * n / 5 && d * d >= n,
        "need ceil(sqrt(N)) <= d <= floor(2N/5)"
    );
    let m = n * n;
    let level = |t: u64| m - (n - t).pow(2);
    let v0 = ((5 * m - 1) / 8).isqrt() + 1;
    let h0 = m - (v0 - 1).pow(2);
    let low = h0 - 4 * n + 4;
    let high = h0 + 1 + 3 * (v0 - n.div_ceil(2) + n.isqrt() / 10);
    // Strict > d^(104/300); integer arithmetic also handles a perfect power.
    let rank = |e| num_bigint::BigUint::from(d).pow(e).nth_root(300) + 1u32;
    let v = 3 * n / 4;
    let a = m - v * v;
    let t = 2 * v + 1;
    let big = |x: u64| u128::from(x);
    let denom = big((n - 1).pow(2));
    let before = big(a + n / 100) * big(m) / denom;
    let ceiling = (big(s + t) * big(n) + big(a - t)) * big(n) / denom;
    Ok(json!({
     "model":"conditional_arithmetic_only","field":"C","assumptions_checked":false,
     "P100Y":{"singletons":[0,level(1)],"interval":[level(2),level(n/2)],"required_levels":level(n/2)-level(2)+3},
     "P174G":{"scalar":m+1,"y":[low,high],"within_4n":low*8+32*n>=3*m && high*8<=3*m+32*n},
     "P176X":{"min_rank_if_applicable":u64::try_from(rank(104))?,"previous":u64::try_from(rank(101))?},
     "P178W":{"before":u64::try_from(before)?,"ceiling":u64::try_from(ceiling)?,"strictly_below_2n":ceiling<big(2*n)}
    }))
}
