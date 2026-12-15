//! Sum and masked XOR of two pinned unsigned operands, including the final carry.
use super::*;
use num_bigint::BigUint as Nat;
#[derive(Debug, Serialize)]
struct Layer {
    support: [String; 3],
    paired: [String; 4],
}
#[derive(Debug, Serialize)]
struct Trace {
    images: String,
    equal_pairs: String,
    layers: Vec<Layer>,
}
// Group output prefixes by the nonempty set of possible carries.
// The second moment synchronizes two runs on their common output.
fn count(n: u32, mask: u128) -> Trace {
    let mut h = [1u8, 0, 0].map(Nat::from);
    let mut p = [1u8, 0, 0, 0].map(Nat::from);
    let mut layers = Vec::new();
    for bit in 0..n {
        let keep = ((mask >> bit) & 1) as usize;
        let mut m = [[[0u32; 2]; 2]; 4];
        for c in 0..2 {
            for x in 0..2 {
                for y in 0..2 {
                    let sum = x + y + c;
                    let label = ((sum & 1) << 1) | ((x ^ y) & keep);
                    m[label][c][sum >> 1] += 1;
                }
            }
        }
        let mut next: [Nat; 3] = Default::default();
        let mut q: [Nat; 4] = Default::default();
        for a in m {
            for (index, weight) in h.iter().enumerate() {
                let mut dst = 0usize;
                for (c, row) in a.iter().enumerate() {
                    if (index + 1) & (1 << c) != 0 {
                        for (d, &v) in row.iter().enumerate() {
                            if v != 0 {
                                dst |= 1 << d;
                            }
                        }
                    }
                }
                if dst != 0 {
                    next[dst - 1] += weight;
                }
            }
            for (i, first) in a.iter().enumerate() {
                for (j, second) in a.iter().enumerate() {
                    for (u, &x) in first.iter().enumerate() {
                        for (v, &y) in second.iter().enumerate() {
                            if x * y != 0 {
                                q[2 * u + v] += &p[2 * i + j] * (x * y);
                            }
                        }
                    }
                }
            }
        }
        h = next;
        p = q;
        layers.push(Layer {
            support: std::array::from_fn(|i| h[i].to_string()),
            paired: std::array::from_fn(|i| p[i].to_string()),
        });
    }
    Trace {
        images: (&h[0] + &h[1] + &h[2] * 2u32).to_string(),
        equal_pairs: (&p[0] + &p[3]).to_string(),
        layers,
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn preserves_final_bit() {
        let p = count(1, 0);
        assert_eq!(p.images, "3");
        assert_eq!(p.equal_pairs, "6");
    }
    #[test]
    fn all_masks_small() {
        for n in 1..=5 {
            for mask in 0..1u128 << n {
                let mut h = BTreeMap::new();
                for x in 0..1u128 << n {
                    for y in 0..1u128 << n {
                        *h.entry((x + y, (x ^ y) & mask)).or_insert(0usize) += 1;
                    }
                }
                let p = count(n, mask);
                assert_eq!(p.images, h.len().to_string());
                assert_eq!(
                    p.equal_pairs,
                    h.values().map(|v| v * v).sum::<usize>().to_string()
                );
            }
        }
    }
}