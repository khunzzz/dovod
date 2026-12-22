//! Eliminate non-Boolean columns from single-copy equations. For a derived
//! row with one remaining word, enumerate its bits and propagate the forced
//! word through the original circuit. Only absence from a complete union
//! excludes a value. None of the assignments are shared between copies.
use super::{
    AcirField, BTreeMap, Circuit, F, Finding, Opcode, OpcodeIndex, Row, Values, Witness,
    division::Bounds, signal_for, to_biguint,
};
use num_traits::One;

const WIDTH: usize = 12;
const BITS: usize = 4;
pub(super) type Domains = BTreeMap<Witness, Vec<F>>;

struct Search<'a> {
    circuit: &'a Circuit<F>,
    bounds: &'a Bounds,
    index: &'a OpcodeIndex,
    constants: &'a Values,
    fuel: usize,
}

impl Search<'_> {
    fn spend(&mut self, cost: usize) -> Option<()> {
        self.fuel = self.fuel.checked_sub(cost)?;
        Some(())
    }

    // Some(false) is a contradiction. None aborts this entire enumeration.
    fn propagate(&mut self, local: &mut Values) -> Option<bool> {
        let mut pending = local.keys().copied().collect::<Vec<_>>();
        while let Some(w) = pending.pop() {
            for &id in self.index.sites(signal_for(w)) {
                self.spend(1)?;
                let Opcode::AssertZero(e) = &self.circuit.opcodes[id] else {
                    continue;
                };
                self.spend(e.linear_combinations.len() + 2 * e.mul_terms.len())?;
                let Some(row) = Row::reduce(e, |v| {
                    local.get(&v).or_else(|| self.constants.get(&v)).copied()
                }) else {
                    continue;
                };
                match row.classify(|v| self.bounds.upper(v), true) {
                    Finding::Empty => return Some(false),
                    Finding::Open => (),
                    Finding::Forced(v, value) => {
                        local.insert(v, value);
                        pending.push(v);
                    }
                }
            }
        }
        Some(true)
    }

    fn enumerate(&mut self, row: &Row, word: Witness) -> Option<Domains> {
        let mut union: Option<Domains> = None;
        let bits = row
            .terms
            .keys()
            .copied()
            .filter(|w| *w != word)
            .collect::<Vec<_>>();
        let scale = -row.terms[&word].inverse();
        for mask in 0..1usize << bits.len() {
            self.spend(1 + row.terms.len())?;
            let mut local = Values::new();
            let mut sum = row.constant;
            for (i, &bit) in bits.iter().enumerate() {
                let value = if mask & (1 << i) == 0 {
                    F::zero()
                } else {
                    F::one()
                };
                sum += row.terms[&bit] * value;
                local.insert(bit, value);
            }
            let value = sum * scale;
            if self
                .bounds
                .upper(word)
                .is_some_and(|max| to_biguint(value) > *max)
            {
                continue;
            }
            local.insert(word, value);
            if !self.propagate(&mut local)? {
                continue;
            }
            if let Some(all) = &mut union {
                self.spend(all.len())?;
                // A wire not fixed in even one feasible branch has no table.
                all.retain(|w, values| {
                    let Some(&v) = local.get(w) else { return false };
                    if !values.contains(&v) {
                        values.push(v);
                    }
                    true
                });
            } else {
                union = Some(local.into_iter().map(|(w, v)| (w, vec![v])).collect());
            }
        }
        Some(union.unwrap_or_default())
    }

    fn run(&mut self, result: &mut Domains) -> Option<()> {
        let mut basis = BTreeMap::<Witness, Row>::new();
        for op in &self.circuit.opcodes {
            let Opcode::AssertZero(e) = op else { continue };
            self.spend(1 + e.linear_combinations.len() + 2 * e.mul_terms.len())?;
            let Some(mut row) = Row::reduce(e, |w| self.constants.get(&w).copied()) else {
                continue;
            };
            let mut combined = false;
            while row.terms.len() <= WIDTH {
                let mut words = row
                    .terms
                    .keys()
                    .copied()
                    .filter(|&w| !self.bounds.upper(w).is_some_and(One::is_one));
                let Some(word) = words.next() else { break };
                if combined && row.terms.len() <= BITS + 1 && words.next().is_none() {
                    for (w, domain) in self.enumerate(&row, word)? {
                        // Either complete table is safe. Retain the smaller one.
                        if result.get(&w).is_none_or(|old| domain.len() < old.len()) {
                            result.insert(w, domain);
                        }
                    }
                }
                let Some(other) = basis.get(&word) else {
                    basis.insert(word, row);
                    break;
                };
                self.spend(row.terms.len() + other.terms.len())?;
                let k = row.terms[&word];
                let l = other.terms[&word];
                row.constant = l * row.constant - k * other.constant;
                for v in row.terms.values_mut() {
                    *v = l * *v;
                }
                for (&w, &v) in &other.terms {
                    *row.terms.entry(w).or_default() += -k * v;
                }
                row.terms.retain(|_, v| !v.is_zero());
                combined = true;
            }
        }
        Some(())
    }
}

pub(super) fn derive(
    circuit: &Circuit<F>,
    bounds: &Bounds,
    index: &OpcodeIndex,
    constants: &Values,
    fuel: usize,
) -> Domains {
    let mut result = Domains::new();
    let mut search = Search {
        circuit,
        bounds,
        index,
        constants,
        fuel,
    };
    // Exhaustion may leave earlier complete tables, never a partial one.
    let _ = search.run(&mut result);
    result
}

#[cfg(test)]
mod tests {
    use super::*;
    use acir::{
        circuit::opcodes::{BlackBoxFuncCall, FunctionInput},
        native_types::Expression,
    };

    #[test]
    fn no_partial_table_at_any_budget_or_when_one_leaf_leaves_a_wire_free() {
        // a+b=x, a+b=1+u, (x-2)t=0. Only the last assignment u=1
        // permits x=2 and leaves t free. There must never be a table for t.
        let [a, b, x, u, t] = [0, 1, 2, 3, 4].map(Witness);
        let sum = |w, offset| {
            let mut row = Expression {
                q_c: offset,
                ..Default::default()
            };
            row.push_addition_term(F::one(), a);
            row.push_addition_term(F::one(), b);
            row.push_addition_term(-F::one(), w);
            Opcode::AssertZero(row)
        };
        let mut gate = Expression::default();
        gate.push_multiplication_term(F::one(), x, t);
        gate.push_addition_term(-F::from(2u32), t);
        let c = Circuit {
            opcodes: vec![
                Opcode::BlackBoxFuncCall(BlackBoxFuncCall::RANGE {
                    input: FunctionInput::Witness(u),
                    num_bits: 1,
                }),
                sum(x, F::zero()),
                sum(u, -F::one()),
                Opcode::AssertZero(gate),
            ],
            ..Default::default()
        };
        let bounds = Bounds::new(&c);
        let index = OpcodeIndex::new(&c);
        let mut complete = false;
        for fuel in 0..=180 {
            let tables = derive(&c, &bounds, &index, &Values::new(), fuel);
            assert!(!tables.contains_key(&t));
            if let Some(domain) = tables.get(&x) {
                assert_eq!(domain, &[F::one(), F::from(2u32)]);
                complete = true;
            }
        }
        assert!(complete);
    }
}
