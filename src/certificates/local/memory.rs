//! Relational memory invariant, indexed by ACIR position, not proof order.
//! A read can follow equal block versions, a single payload witness, or
//! a bounded table of the addresses that actually affect its value.
mod select;
use super::{
    BTreeMap, BTreeSet, Circuit, F, Known, Opcode, OpcodeIndex, Trace, Witness, signal_for,
};
use crate::field::to_usize;
use acir::{
    AcirField,
    circuit::opcodes::{BlockId, MemOpKind},
};
use color_eyre::eyre::{Result, ensure, eyre};
use std::collections::HashMap;

#[derive(Default)]
pub(super) struct Plan {
    previous: BTreeMap<usize, usize>,
    consumers: BTreeMap<usize, Vec<usize>>,
    source: BTreeMap<usize, Witness>,
    needed: BTreeMap<usize, Vec<Witness>>,
}

#[derive(Clone, Default)]
pub(super) struct State {
    equal: BTreeSet<usize>,
    // Checking a late initializer must not repeatedly scan a large prefix.
    checked: BTreeMap<usize, usize>,
}

struct Block<'a> {
    version: usize,
    len: usize,
    initial: &'a [Witness],
    slots: BTreeMap<usize, Witness>,
    uniform: Option<Witness>,
}

impl Plan {
    pub(super) fn build(c: &Circuit<F>, index: &mut OpcodeIndex) -> Result<Self> {
        // Only a constant ACIR equation licenses bypassing a disjoint store.
        // A determined index can still take any value across different inputs.
        let mut constants = BTreeMap::new();
        for op in &c.opcodes {
            if let Opcode::AssertZero(e) = op
                && e.mul_terms.is_empty()
                && let &[(k, w)] = e.linear_combinations.as_slice()
                && (k == F::one() || k == -F::one())
            {
                constants.insert(w, -k * e.q_c);
            }
        }
        let mut blocks = HashMap::<BlockId, Block>::new();
        let mut plan = Plan::default();
        let mut fuel = 200_000;
        for (id, opcode) in c.opcodes.iter().enumerate() {
            match opcode {
                Opcode::MemoryInit { block_id, init, .. } => {
                    let block = Block {
                        version: id,
                        len: init.len(),
                        initial: init,
                        slots: BTreeMap::new(),
                        uniform: init
                            .first()
                            .copied()
                            .filter(|x| init.iter().all(|w| w == x)),
                    };
                    ensure!(
                        blocks.insert(*block_id, block).is_none(),
                        "duplicate MemoryInit"
                    );
                }
                Opcode::MemoryOp { block_id, op } => {
                    let b = blocks
                        .get_mut(block_id)
                        .ok_or_else(|| eyre!("missing MemoryInit"))?;
                    ensure!(b.len > 0, "empty memory block");
                    let slot = constants
                        .get(&op.index)
                        .map(|&x| {
                            to_usize(x)
                                .filter(|&i| i < b.len)
                                .ok_or_else(|| eyre!("invalid constant memory index"))
                        })
                        .transpose()?;
                    plan.previous.insert(id, b.version);
                    plan.consumers.entry(b.version).or_default().push(id);
                    match op.operation {
                        MemOpKind::Write => {
                            b.version = id;
                            b.uniform = b.uniform.filter(|&w| w == op.value);
                            if let Some(i) = slot {
                                b.slots.insert(i, op.value);
                            } else {
                                // It may overwrite any old slot in either copy.
                                b.initial = &[];
                                b.slots.clear();
                            }
                        }
                        MemOpKind::Read => {
                            let source = match &c.opcodes[b.version] {
                                Opcode::MemoryOp { op: prev, .. } if prev.index == op.index => {
                                    // read(store(a,i,v),i)=v even when i varies.
                                    Some(prev.value)
                                }
                                _ => b.uniform.or_else(|| {
                                    let i = slot?;
                                    b.slots.get(&i).or_else(|| b.initial.get(i)).copied()
                                }),
                            };
                            if let Some(w) = source {
                                plan.source.insert(id, w);
                                index.watch(signal_for(w), id);
                            } else if fuel > 0
                                && let Some(needs) = select::requirements(
                                    c,
                                    id,
                                    &plan.previous,
                                    &constants,
                                    &mut fuel,
                                )
                            {
                                for &w in &needs {
                                    index.watch(signal_for(w), id);
                                }
                                plan.needed.insert(id, needs);
                            }
                        }
                    }
                }
                _ => {}
            }
        }
        Ok(plan)
    }

    pub(super) fn consumers(&self, version: usize) -> impl Iterator<Item = usize> + '_ {
        self.consumers.get(&version).into_iter().flatten().copied()
    }

    pub(super) fn step(
        &self,
        c: &Circuit<F>,
        id: usize,
        known: &mut Known,
        trace: Option<&Trace>,
    ) -> Option<Vec<Witness>> {
        match c.opcodes.get(id)? {
            Opcode::MemoryInit { init, .. } => {
                let checked = known.memory.checked.entry(id).or_default();
                while let Some(w) = init.get(*checked) {
                    if !known.wires.contains(w) {
                        return None;
                    }
                    *checked += 1;
                }
            }
            Opcode::MemoryOp { op, .. } => {
                let prev = self.previous.get(&id)?;
                let common = known.memory.equal.contains(prev) && known.wires.contains(&op.index);
                match op.operation {
                    MemOpKind::Write => {
                        if !common || !known.wires.contains(&op.value) {
                            return None;
                        }
                    }
                    MemOpKind::Read => {
                        let source = self.source.get(&id).filter(|w| known.wires.contains(w));
                        if !common && source.is_none() {
                            let needs = self.needed.get(&id)?;
                            if !needs.iter().all(|w| known.wires.contains(w)) {
                                return None;
                            }
                        }
                        if !known.wires.insert(op.value) {
                            return None;
                        }
                        if let Some(t) = trace {
                            let reason = match source {
                                Some(w) => format!("source w{}", w.0),
                                None if common => {
                                    format!("equal block E{prev} and equal index w{}", op.index.0)
                                }
                                None => format!("address table needs {:?}", self.needed[&id]),
                            };
                            t.log(
                                4,
                                "memory",
                                format_args!("E{id} {reason} => Δw{} = 0", op.value.0),
                            );
                        }
                        return Some(vec![op.value]);
                    }
                }
            }
            _ => return None,
        }
        known.memory.equal.insert(id);
        if let Some(t) = trace {
            t.log(
                4,
                "memory",
                format_args!("E{id} equal block after {0}", c.opcodes[id]),
            );
        }
        Some(vec![])
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use acir::{
        circuit::opcodes::{BlockType, MemOp},
        native_types::Expression,
    };

    // Four stored values and three addresses independently use one of
    // {0, 1, common input, free a, free b}. Test every alias pattern.
    #[test]
    fn two_writes_match_concrete_two_cell_execution() {
        let block_id = BlockId::new(0);
        let mut c = Circuit::<F>::default();
        for i in [0, 1] {
            let mut e = Expression {
                q_c: -F::from(i),
                ..Default::default()
            };
            e.push_addition_term(F::one(), Witness(i));
            c.opcodes.push(Opcode::AssertZero(e));
        }
        let mut proved = 0;
        let mut ambiguous = 0;
        for mut n in 0..5usize.pow(7) {
            let ids: [usize; 7] = std::array::from_fn(|_| {
                let w = n % 5;
                n /= 5;
                w
            });
            let [x, y, i, v, j, u, r] = ids.map(|id| Witness(id as u32));
            c.opcodes.truncate(2);
            c.opcodes.extend([
                Opcode::MemoryInit {
                    block_id,
                    init: vec![x, y],
                    block_type: BlockType::Memory,
                },
                Opcode::MemoryOp {
                    block_id,
                    op: MemOp::write_to_mem_index(i, v),
                },
                Opcode::MemoryOp {
                    block_id,
                    op: MemOp::write_to_mem_index(j, u),
                },
                Opcode::MemoryOp {
                    block_id,
                    op: MemOp::read_at_mem_index(r, Witness(5)),
                },
            ]);
            let plan = Plan::build(&c, &mut OpcodeIndex::new(&c)).unwrap();
            let mut known = Known {
                wires: [Witness(0), Witness(1), Witness(2)].into(),
                ..Default::default()
            };
            for op in 2..6 {
                plan.step(&c, op, &mut known, None);
            }
            let accepted = known.wires.contains(&Witness(5));
            let execute = |input: usize, bits: usize| {
                let values = [0, 1, input, bits & 1, bits >> 1];
                let [x, y, i, v, j, u, r] = ids.map(|id| values[id]);
                let mut cells = [x, y];
                cells[i] = v;
                cells[j] = u;
                cells[r]
            };
            let unique = (0..2).all(|p| (1..4).all(|ab| execute(p, 0) == execute(p, ab)));
            assert_eq!(accepted, unique, "mismatch for {ids:?}");
            proved += usize::from(accepted);
            ambiguous += usize::from(!unique);
        }
        assert!(proved > 0 && ambiguous > 0);
        eprintln!("two-cell cases: {proved} proved, {ambiguous} ambiguous");
    }
}
