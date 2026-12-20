//! Determine which address coordinates and payloads a read actually needs.
//! Other constraints may relate addresses, so the Cartesian product used
//! here is an overapproximation. No sampled or hinted values are used.
use super::{BTreeMap, BTreeSet, Circuit, F, Opcode, Witness};
use crate::field::to_usize;
use acir::circuit::opcodes::MemOp;

const MAX_WRITES: usize = 8;
const MAX_ROWS: usize = 1024;

#[derive(Clone, Copy, PartialEq, Eq)]
enum Value {
    Constant(F),
    Wire(Witness),
}

// A cell containing an address witness holds its *current assignment*.
// Other nonconstant payloads stay symbolic, even when they are determined.
pub(super) fn requirements(
    c: &Circuit<F>,
    read: usize,
    previous: &BTreeMap<usize, usize>,
    constants: &BTreeMap<Witness, F>,
    fuel: &mut usize,
) -> Option<Vec<Witness>> {
    let Opcode::MemoryOp { op, .. } = c.opcodes.get(read)? else {
        return None;
    };
    let mut addresses = vec![op.index];
    let mut writes: Vec<&MemOp> = vec![];
    let mut site = read;
    let initial = loop {
        site = *previous.get(&site)?;
        match &c.opcodes[site] {
            Opcode::MemoryInit { init, .. } => break init,
            Opcode::MemoryOp { op, .. } if writes.len() < MAX_WRITES => {
                writes.push(op); // newest first
                addresses.push(op.index);
            }
            _ => return None,
        }
    };
    let n = initial.len();
    addresses.retain(|w| !constants.contains_key(w));
    addresses.sort_unstable();
    addresses.dedup();
    let rows = n.checked_pow(addresses.len() as u32)?;
    if n == 0 || rows > MAX_ROWS {
        return None;
    }
    *fuel = fuel.checked_sub(rows * (1 + writes.len() + addresses.len()))?;

    let mut stride = 1;
    let mut axes = BTreeMap::new();
    for &w in &addresses {
        axes.insert(w, stride);
        stride *= n;
    }
    let mut values = Vec::with_capacity(rows);
    let mut needs = BTreeSet::new();
    for row in 0..rows {
        let address = |w: Witness| match axes.get(&w) {
            Some(step) => Some((row / step) % n),
            None => to_usize(*constants.get(&w)?),
        };
        let i = address(op.index)?;
        let mut source = *initial.get(i)?;
        for write in &writes {
            if address(write.index)? == i {
                source = write.value;
                break;
            }
        }
        let value = if let Some(&v) = constants.get(&source) {
            Value::Constant(v)
        } else if axes.contains_key(&source) {
            Value::Constant(F::from(address(source)? as u64))
        } else {
            needs.insert(source);
            Value::Wire(source)
        };
        // Any two points in one fiber can be joined by adjacent changes
        // of a single digit. Record every axis with a nonconstant edge.
        for (&w, &step) in &axes {
            if (row / step) % n != 0 && values[row - step] != value {
                needs.insert(w);
            }
        }
        values.push(value);
    }
    Some(needs.into_iter().collect())
}
