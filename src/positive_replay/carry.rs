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
use acir::circuit::opcodes::{BlackBoxFuncCall as BB, FunctionInput as Input};
#[derive(Debug, Serialize)]
pub(crate) struct Proof {
    id: String,
    sha: String,
    width: u32,
    mask: String,
    inputs: String,
    targets: [u32; 4],
    #[serde(flatten)]
    trace: Trace,
}
fn rows() -> Result<Vec<Reference>> {
    let r: Vec<Reference> = serde_json::from_str(include_str!("carry_catalog.json"))?;
    ensure!(r.len() == 15, "incomplete carry catalog");
    Ok(r)
}
pub(crate) fn proof(a: &LoadedArtifact) -> Result<Proof> {
    let [p] = a.programs.as_slice() else {
        bail!("carry proof needs one program")
    };
    ensure!(
        a.noir_version.as_deref() == Some(VERSION),
        "carry version mismatch"
    );
    let mut matched = rows()?.into_iter().filter(|r| r.bytecode == p.program);
    let r = matched
        .next()
        .ok_or_else(|| eyre!("outside fixed RND-027 series"))?;
    ensure!(matched.next().is_none(), "duplicate carry program");
    derive(r)
}
fn derive(r: Reference) -> Result<Proof> {
    let [f] = r.bytecode.functions.as_slice() else {
        bail!("single circuit only")
    };
    ensure!(
        r.bytecode.unconstrained_functions.is_empty()
            && f.private_parameters
                .iter()
                .map(|w| w.witness_index())
                .eq([0, 1])
            && f.public_parameters.indices().is_empty()
            && f.return_values.indices() == [2, 3],
        "carry interface"
    );
    let [
        Opcode::BlackBoxFuncCall(BB::XOR {
            lhs: Input::Witness(x),
            rhs: Input::Witness(y),
            num_bits: n,
            output: t,
        }),
        Opcode::BlackBoxFuncCall(BB::AND {
            lhs: Input::Witness(src),
            rhs: Input::Constant(k),
            num_bits: b,
            output: u,
        }),
        Opcode::AssertZero(sum),
        Opcode::AssertZero(copy),
    ] = f.opcodes.as_slice()
    else {
        bail!("carry structure")
    };
    ensure!(
        [x, y, t, src, u].map(|w| w.witness_index()) == [0, 1, 4, 4, 5]
            && n == b
            && (1..=128).contains(n),
        "bit binding"
    );
    let mask = u128::try_from(crate::field::to_biguint(*k)).map_err(|_| eyre!("mask too wide"))?;
    ensure!(
        128 - mask.leading_zeros() <= *n
            && (Nat::from(1u8) << (*n + 1)) < crate::translate::field_modulus(),
        "width or field"
    );
    for (eq, dst, ins) in [(sum, 2u32, &[0u32, 1][..]), (copy, 3, &[5][..])] {
        let c: BTreeMap<_, _> = eq
            .linear_combinations
            .iter()
            .map(|(a, w)| (w.witness_index(), *a))
            .collect();
        ensure!(
            eq.mul_terms.is_empty()
                && eq.q_c == F::zero()
                && c.len() == ins.len() + 1
                && c.len() == eq.linear_combinations.len(),
            "carry linear shape"
        );
        let pivot = *c.get(&dst).ok_or_else(|| eyre!("no destination"))?;
        ensure!(
            pivot != F::zero()
                && ins
                    .iter()
                    .all(|i| c.get(i).is_some_and(|v| *v + pivot == F::zero())),
            "carry equation"
        );
    }
    Ok(Proof {
        id: r.id,
        sha: r.sha,
        width: *n,
        mask: mask.to_string(),
        inputs: (Nat::from(1u8) << (2 * *n)).to_string(),
        targets: [4, 5, 2, 3],
        trace: count(*n, mask),
    })
}
impl Proof {
    pub(crate) fn bind(&self, reports: &[ProgramReport]) -> Result<()> {
        let [p] = reports else {
            bail!("carry report count")
        };
        let [c] = p.circuits.as_slice() else {
            bail!("carry circuit count")
        };
        ensure!(
            c.index == 0
                && c.fixed_witnesses == [0, 1]
                && c.return_values == [2, 3]
                && c.targets.len() == self.targets.len(),
            "carry report interface"
        );
        for &w in &self.targets {
            let role = if w < 4 {
                TargetCategory::Output
            } else {
                TargetCategory::Intermediate
            };
            ensure!(
                c.targets
                    .iter()
                    .any(|t| t.witness_index == w && t.category == role),
                "carry role"
            );
        }
        Ok(())
    }
}
#[cfg(test)]
mod binding_tests {
    use super::*;
    #[test]
    fn altered_sum() {
        let mut r = rows().unwrap().remove(0);
        let Opcode::AssertZero(eq) = &mut r.bytecode.functions[0].opcodes[2] else {
            panic!()
        };
        eq.q_c = F::one();
        assert!(derive(r).is_err());
    }
    #[test]
    fn no_name_dependency() {
        for mut r in rows().unwrap() {
            r.id.clear();
            r.sha.clear();
            let p = derive(r).unwrap();
            assert_eq!(p.trace.layers.len(), p.width as usize);
        }
    }
    #[test]
    fn different_width() {
        let mut r = rows().unwrap().remove(0);
        let Opcode::BlackBoxFuncCall(BB::AND { num_bits, .. }) =
            &mut r.bytecode.functions[0].opcodes[1]
        else {
            panic!()
        };
        *num_bits += 1;
        assert!(derive(r).is_err());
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
