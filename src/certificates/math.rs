//! Display only: use original ACIR indices and coefficients from the checked proof.
use super::{Proof, auto::Trace, command::Claim};
use crate::{
    field::{field_modulus, to_biguint},
    weighted::{
        residue,
        schema::{Coefficient, Terms},
    },
};
use acir::{
    AcirField, FieldElement as F,
    circuit::{Circuit, Opcode},
    native_types::{Expression, Witness},
};

pub(super) fn goal(trace: &Trace, claim: &Claim, c: &Circuit<F>) {
    let names = c
        .circuit_arguments()
        .iter()
        .map(|w| format!("w{}", w.0))
        .collect::<Vec<_>>()
        .join(", ");
    trace.log(
        4,
        "goal",
        format_args!(
            "p{}/c{}/w{} BN254 fixed=[{names}]",
            claim.program, claim.circuit, claim.witness
        ),
    );
}

// Choose the smaller representative for readability, never a lossy machine integer.
fn sum(terms: impl IntoIterator<Item = (F, String)>) -> String {
    let mut out = String::new();
    for (k, monomial) in terms {
        if k.is_zero() {
            continue;
        }
        let (pos, neg) = (to_biguint(k), to_biguint(-k));
        if neg < pos {
            out.push_str(if out.is_empty() { "-" } else { " - " });
        } else if !out.is_empty() {
            out.push_str(" + ");
        }
        if monomial.is_empty() || (k != F::one() && k != -F::one()) {
            out.push_str(&pos.min(neg).to_string());
            if !monomial.is_empty() {
                out.push('*');
            }
        }
        out.push_str(&monomial);
    }
    if out.is_empty() {
        out.push('0');
    }
    out
}

fn terms<'a>(
    e: &'a Expression<F>,
    omit: &'a [(Witness, F)],
) -> impl Iterator<Item = (F, String)> + 'a {
    e.mul_terms
        .iter()
        .map(|&(k, x, y)| {
            (
                k,
                if x == y {
                    format!("w{}^2", x.0)
                } else {
                    format!("w{}*w{}", x.0, y.0)
                },
            )
        })
        .chain(
            e.linear_combinations
                .iter()
                .filter(|(_, w)| !omit.iter().any(|(x, _)| x == w))
                .map(|&(k, w)| (k, format!("w{}", w.0))),
        )
        .chain(std::iter::once((e.q_c, String::new())))
}

pub(super) fn equation(trace: &Trace, c: &Circuit<F>, id: usize) {
    if let Opcode::AssertZero(e) = &c.opcodes[id] {
        trace.log(
            4,
            "equation",
            format_args!("E{id}: {} = 0", sum(terms(e, &[]))),
        );
    }
}

// Keep substitutions as a straight-line program: expanding each previous step
// recursively could turn a short chain of squarings into exponential output.
pub(super) fn rank(t: &Trace, c: &Circuit<F>, block: &[usize], rows: &[Vec<(Witness, F)>]) {
    for &id in block {
        equation(t, c, id);
    }
    // Remove the linear columns identified by the checker. Products stay intact:
    // a known gated product does not imply that either factor is determined.
    let rhs = |id: usize, scale: F| {
        let Opcode::AssertZero(e) = &c.opcodes[id] else {
            unreachable!("checked rank row")
        };
        sum(terms(e, &rows[0]).map(|(k, m)| (-k * scale, m)))
    };
    let (x, a) = rows[0][0];
    if let [id] = block {
        t.log(
            4,
            "substitute",
            format_args!("E{id} => w{} = {}", x.0, rhs(*id, a.inverse())),
        );
        return;
    }
    let (i, j) = (block[0], block[1]);
    let (y, b) = rows[0][1];
    let (u, v) = (rows[1][0].1, rows[1][1].1);
    let det = sum([(a * v - b * u, String::new())]);
    t.log(
        4,
        "rank",
        format_args!(
            "E{i},E{j} det={det} != 0; R{i} = {}; R{j} = {}",
            rhs(i, F::one()),
            rhs(j, F::one())
        ),
    );
    for (w, k, l) in [(x, v, -b), (y, -u, a)] {
        let numerator = sum([(k, format!("R{i}")), (l, format!("R{j}"))]);
        t.log(
            4,
            "substitute",
            format_args!("w{} = ({numerator})/({det})", w.0),
        );
    }
}

fn polynomial(row: &Terms, wires: &[u32]) -> Option<String> {
    let modulus = field_modulus();
    let mut result = Vec::new();
    // Producer emits canonical residues in ascending exponent-vector order.
    for (coefficient, powers) in row.iter().rev() {
        let Coefficient::Residue(text) = coefficient else {
            return None;
        };
        let k = residue(text, &modulus).ok()?;
        let monomial = wires
            .iter()
            .zip(powers)
            .filter_map(|(w, &power)| match power {
                0 => None,
                1 => Some(format!("w{w}")),
                _ => Some(format!("w{w}^{power}")),
            })
            .collect::<Vec<_>>()
            .join("*");
        result.push((k, monomial));
    }
    Some(sum(result))
}

pub(super) fn identity(trace: &Trace, c: &Circuit<F>, proof: &Proof) {
    let s = &proof.statement;
    let render = |row: &Terms| polynomial(row, &s.witnesses);
    for (target, step) in s.via.iter().chain([&s.witness]).zip(&proof.steps) {
        let Some(h) = render(&step.h) else { return };
        let mut rhs = Vec::new();
        let mut used = Vec::new();
        for (&id, factor) in s.opcodes.iter().zip(&step.multipliers) {
            if factor.is_empty() {
                continue;
            }
            let Some(m) = render(factor) else { return };
            equation(trace, c, id);
            used.push(format!("E{id}"));
            rhs.push(if m == "1" {
                format!("E{id}")
            } else {
                format!("({m})*E{id}")
            });
        }
        let (combination, premise) = if used.is_empty() {
            ("0".to_owned(), String::new())
        } else {
            (rhs.join(" + "), format!("{} = 0 => ", used.join(" = ")))
        };
        trace.log(
            4,
            "identity",
            format_args!("w{target} - ({h}) = {combination}"),
        );
        trace.log(4, "substitute", format_args!("{premise}w{target} = {h}"));
    }
}
