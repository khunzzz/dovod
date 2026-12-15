//! Word-local certificates on fixed author controls; no external catalog.
use super::*;
use acir::circuit::opcodes::{BlackBoxFuncCall as BB, FunctionInput as Input};
use num_bigint::BigUint;
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct WordRef {
    id: String,
    sha: String,
    m: u32,
    n: u32,
    #[serde(deserialize_with = "Program::deserialize_program_base64")]
    bytecode: Program<F>,
}
#[derive(Debug, Serialize)]
struct Link {
    opcode: usize,
    kind: &'static str,
    witness: u32,
}
#[derive(Debug, Serialize)]
pub(crate) struct WordProof {
    id: String,
    sha: String,
    m: u32,
    n: u32,
    scope: &'static str,
    links: Vec<Link>,
    tables: BTreeMap<u32, Vec<u8>>,
    inputs: String,
    images: String,
    spectrum: BTreeMap<String, String>,
}
fn word_catalog() -> Result<Vec<WordRef>> {
    let rows: Vec<WordRef> = serde_json::from_str(include_str!("word_catalog.json"))?;
    ensure!(rows.len() == 12, "incomplete word controls");
    Ok(rows)
}
pub(crate) fn proof(a: &LoadedArtifact) -> Result<WordProof> {
    let [p] = a.programs.as_slice() else {
        bail!("word proof requires one program")
    };
    ensure!(
        a.noir_version.as_deref() == Some(VERSION),
        "word version mismatch"
    );
    let mut found = word_catalog()?
        .into_iter()
        .filter(|r| r.bytecode == p.program);
    let row = found
        .next()
        .ok_or_else(|| eyre!("outside fixed RND-026 controls"))?;
    ensure!(found.next().is_none(), "duplicate program");
    derive(&row)
}
// Each nibble has one bit per local input 2*x+y. High positions allow only x=0.
fn operand(v: &Input<F>, tables: &BTreeMap<u32, Vec<u8>>, m: u32, n: u32) -> Result<Vec<u8>> {
    match v {
        Input::Witness(w) => tables
            .get(&w.witness_index())
            .cloned()
            .ok_or_else(|| eyre!("missing operand")),
        Input::Constant(c) => {
            let a = crate::field::to_biguint(*c);
            ensure!(a.bits() <= u64::from(n), "wide constant");
            Ok((0..n)
                .map(|i| {
                    if !a.bit(i.into()) {
                        0
                    } else if i < m {
                        15
                    } else {
                        3
                    }
                })
                .collect())
        }
    }
}
fn derive(r: &WordRef) -> Result<WordProof> {
    let (m, n) = (r.m, r.n);
    ensure!((1..=128).contains(&n) && m > 0 && m <= n, "width");
    let [f] = r.bytecode.functions.as_slice() else {
        bail!("single function only")
    };
    ensure!(
        r.bytecode.unconstrained_functions.is_empty()
            && f.private_parameters
                .iter()
                .map(|w| w.witness_index())
                .eq([0, 1])
            && f.public_parameters.indices().is_empty()
            && f.return_values.indices() == [2, 3],
        "word interface"
    );
    let mut tables: BTreeMap<u32, Vec<u8>> = BTreeMap::from([
        (0, (0..n).map(|i| if i < m { 12 } else { 0 }).collect()),
        (1, (0..n).map(|i| if i < m { 10 } else { 2 }).collect()),
    ]);
    let mut links = vec![];
    let mut range = false;
    for (opcode, op) in f.opcodes.iter().enumerate() {
        let (w, kind, values) = match op {
            Opcode::BlackBoxFuncCall(BB::RANGE {
                input: Input::Witness(w),
                num_bits,
            }) => {
                ensure!(
                    !range && opcode == 0 && w.witness_index() == 0 && *num_bits == m && m < n,
                    "range binding"
                );
                ensure!(
                    tables[&0][m as usize..].iter().all(|&x| x == 0),
                    "zero extension"
                );
                range = true;
                links.push(Link {
                    opcode,
                    kind: "range",
                    witness: 0,
                });
                continue;
            }
            Opcode::BlackBoxFuncCall(
                bb @ (BB::AND {
                    lhs,
                    rhs,
                    num_bits,
                    output,
                }
                | BB::XOR {
                    lhs,
                    rhs,
                    num_bits,
                    output,
                }),
            ) => {
                ensure!(
                    *num_bits == n && output.witness_index() > 3,
                    "bit width or destination"
                );
                let x = operand(lhs, &tables, m, n)?;
                let y = operand(rhs, &tables, m, n)?;
                let and = matches!(bb, BB::AND { .. });
                (
                    output.witness_index(),
                    if and { "and" } else { "xor" },
                    x.into_iter()
                        .zip(y)
                        .map(|(a, b)| if and { a & b } else { a ^ b })
                        .collect(),
                )
            }
            Opcode::AssertZero(eq) => {
                let [(a, x), (b, y)] = eq.linear_combinations.as_slice() else {
                    bail!("not a copy")
                };
                ensure!(
                    eq.mul_terms.is_empty()
                        && eq.q_c == F::zero()
                        && *a != F::zero()
                        && *a + *b == F::zero(),
                    "noncopy row"
                );
                let (dst, src) = if tables.contains_key(&x.witness_index()) {
                    (y, x)
                } else {
                    (x, y)
                };
                ensure!(matches!(dst.witness_index(), 2 | 3), "copy destination");
                (
                    dst.witness_index(),
                    "copy",
                    operand(&Input::Witness(*src), &tables, m, n)?,
                )
            }
            _ => bail!("outside word proof"),
        };
        ensure!(tables.insert(w, values).is_none(), "repeated definition");
        links.push(Link {
            opcode,
            kind,
            witness: w,
        });
    }
    ensure!(
        range == (m < n) && tables.contains_key(&2) && tables.contains_key(&3),
        "incomplete word proof"
    );
    let mut counts = BTreeMap::from([(BigUint::from(1u8), BigUint::from(1u8))]);
    for j in 0..n as usize {
        let mut frequencies = [0u8; 4];
        for i in 0..if j < m as usize { 4 } else { 2 } {
            let pair = (((tables[&2][j] >> i) & 1) << 1) | ((tables[&3][j] >> i) & 1);
            frequencies[pair as usize] += 1;
        }
        let mut updated = BTreeMap::<BigUint, BigUint>::new();
        for (k, v) in &counts {
            for num in frequencies.iter().copied().filter(|&q| q > 0) {
                *updated.entry(k * u32::from(num)).or_default() += v;
            }
        }
        counts = updated;
    }
    let inputs = BigUint::from(1u8) << (m + n) as usize;
    ensure!(
        counts.iter().map(|(k, v)| k * v).sum::<BigUint>() == inputs,
        "spectrum total"
    );
    let images = counts.values().sum::<BigUint>();
    Ok(WordProof {
        id: r.id.clone(),
        sha: r.sha.clone(),
        scope: "rnd026_unsigned_words",
        m,
        n,
        links,
        tables,
        inputs: inputs.to_string(),
        images: images.to_string(),
        spectrum: counts
            .into_iter()
            .map(|(k, v)| (k.to_string(), v.to_string()))
            .collect(),
    })
}
impl WordProof {
    pub(crate) fn bind(&self, programs: &[ProgramReport]) -> Result<()> {
        let [p] = programs else {
            bail!("word report count")
        };
        let [c] = p.circuits.as_slice() else {
            bail!("word circuit count")
        };
        ensure!(
            c.index == 0 && c.fixed_witnesses == [0, 1] && c.return_values == [2, 3],
            "word report shape"
        );
        let mut keys: BTreeMap<_, _> = self
            .tables
            .keys()
            .copied()
            .filter(|&w| w > 1)
            .map(|w| {
                (
                    w,
                    if w < 4 {
                        TargetCategory::Output
                    } else {
                        TargetCategory::Intermediate
                    },
                )
            })
            .collect();
        for t in &c.targets {
            ensure!(
                keys.remove(&t.witness_index) == Some(t.category),
                "word target role"
            );
        }
        ensure!(keys.is_empty(), "word targets missing");
        Ok(())
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn small_images() {
        let mut rows = word_catalog().unwrap();
        assert_eq!(rows.len(), 12);
        for r in &mut rows {
            let key = r.id.clone();
            r.id.clear();
            r.sha.clear();
            let proof = derive(r).unwrap();
            if r.n == 8 {
                let want = if key.contains("swap") {
                    "65536"
                } else if key.contains("merge") {
                    "6561"
                } else {
                    "4096"
                };
                assert_eq!(proof.images, want);
            }
        }
    }
    #[test]
    fn width_is_not_a_hint() {
        let mut r = word_catalog().unwrap().remove(1);
        r.m = 16;
        assert!(derive(&r).is_err());
    }
    #[test]
    fn reject_wrong_copy() {
        let mut r = word_catalog().unwrap().remove(0);
        let Some(Opcode::AssertZero(eq)) = r.bytecode.functions[0].opcodes.last_mut() else {
            panic!()
        };
        eq.q_c = F::one();
        assert!(derive(&r).is_err());
    }
}
