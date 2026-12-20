//! Two rows L*h + c*(1-z) = 0 and L*z = 0 force z = [L == 0].
//! At L == 0 they say nothing about h. Only a separate z*h = 0
//! (or z*(h-H) = 0 with constant H) can pin that branch here.
use super::{AcirField, BTreeMap, BTreeSet, Circuit, F, Known, Opcode, Witness};
use acir::native_types::Expression;

// Remove the common witness from every product and normalize the remaining
// affine form up to NONZERO scalar. Include the offset in the key. Restrict
// to distinct nonzero columns so repeated terms cannot hide cancellation.
#[derive(PartialEq, Eq, PartialOrd, Ord)]
struct Form {
    terms: Vec<(Witness, F)>,
    offset: F,
}

fn factor(e: &Expression<F>, w: Witness, offset: F) -> Option<Form> {
    let mut terms = Vec::new();
    for &(k, x, y) in &e.mul_terms {
        let v = if x == w {
            y
        } else if y == w {
            x
        } else {
            return None;
        };
        if v == w || k.is_zero() {
            return None;
        }
        terms.push((v, k));
    }
    terms.sort_unstable_by_key(|t| t.0);
    if terms.windows(2).any(|p| p[0].0 == p[1].0) {
        return None;
    }
    let scale = terms.first()?.1.inverse();
    Some(Form {
        terms: terms.into_iter().map(|(v, k)| (v, k * scale)).collect(),
        offset: offset * scale,
    })
}

struct Rule {
    inputs: Vec<Witness>,
    z: Witness,
    anchored_hint: Option<Witness>,
}

#[derive(Default)]
pub(super) struct Indicators(BTreeMap<usize, Vec<Rule>>);

impl Indicators {
    pub(super) fn new(c: &Circuit<F>) -> Self {
        let mut guards = BTreeSet::new();
        let mut anchors = BTreeSet::new();
        for op in &c.opcodes {
            let Opcode::AssertZero(e) = op else { continue };
            let Some(&(_, a, b)) = e.mul_terms.first() else {
                continue;
            };
            if !e.q_c.is_zero() {
                continue;
            }
            for (z, h) in [(a, b), (b, a)] {
                let offset = match e.linear_combinations.as_slice() {
                    [] => F::zero(),
                    &[(k, w)] if w == z => k,
                    _ => continue,
                };
                if let Some(form) = factor(e, z, offset) {
                    if form.terms.len() == 1 {
                        anchors.insert((z, h));
                    }
                    guards.insert((z, form));
                }
            }
        }
        let mut result = Self::default();
        for (id, op) in c.opcodes.iter().enumerate() {
            let Opcode::AssertZero(e) = op else { continue };
            let Some(&(_, a, b)) = e.mul_terms.first() else {
                continue;
            };
            if e.q_c.is_zero() {
                continue;
            }
            for h in [a, b] {
                let (offset, l, z) = match *e.linear_combinations.as_slice() {
                    [(l, z)] => (F::zero(), l, z),
                    [(k, w), (l, z)] if w == h => (k, l, z),
                    [(l, z), (k, w)] if w == h => (k, l, z),
                    _ => continue,
                };
                if l != -e.q_c || h == z {
                    continue;
                }
                let Some(form) = factor(e, h, offset) else {
                    continue;
                };
                let inputs: Vec<_> = form.terms.iter().map(|t| t.0).collect();
                if !inputs.contains(&z) && guards.contains(&(z, form)) {
                    result.0.entry(id).or_default().push(Rule {
                        inputs,
                        z,
                        anchored_hint: anchors.contains(&(z, h)).then_some(h),
                    });
                }
            }
        }
        result
    }

    pub(super) fn apply(&self, id: usize, known: &mut Known) -> Option<Vec<Witness>> {
        for rule in self.0.get(&id)? {
            if !rule.inputs.iter().all(|w| known.wires.contains(w)) {
                continue;
            }
            let wake: Vec<_> = std::iter::once(rule.z)
                .chain(rule.anchored_hint)
                .filter(|&w| known.wires.insert(w))
                .collect();
            if !wake.is_empty() {
                return Some(wake);
            }
        }
        None
    }
}
