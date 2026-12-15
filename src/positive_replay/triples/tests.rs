use super::*;

#[test]
fn all_candidates() {
    let report = prove(1).unwrap();
    assert_eq!(report.records.len(), 12);
    assert_eq!(
        report.inverse_matches.iter().map(Vec::len).sum::<usize>(),
        14
    );
    assert_eq!(
        serde_json::to_vec(&report).unwrap(),
        serde_json::to_vec(&prove(2).unwrap()).unwrap()
    );
    assert!(prove(0).is_err());
}
#[test]
fn reject_repeated_slot() {
    let mut e = entries().unwrap().remove(0);
    let Opcode::Call { outputs, .. } = &mut e.bytecode.functions[0].opcodes[0] else {
        panic!()
    };
    outputs[1] = outputs[0];
    assert!(extract(&e).is_err());
}
#[test]
fn reject_unknown_input() {
    let mut e = entries().unwrap().remove(0);
    let Opcode::Call {
        inputs, outputs, ..
    } = &mut e.bytecode.functions[0].opcodes[0]
    else {
        panic!()
    };
    inputs[0] = outputs[0];
    assert!(extract(&e).is_err());
}
#[test]
fn reject_missing_argument() {
    let mut e = entries().unwrap().remove(0);
    let Opcode::Call { inputs, .. } = &mut e.bytecode.functions[0].opcodes[0] else {
        panic!()
    };
    inputs.pop();
    assert!(extract(&e).is_err());
}
#[test]
fn reject_square() {
    let mut e = entries().unwrap().remove(0);
    let Opcode::AssertZero(eq) = &mut e.bytecode.functions[1].opcodes[2] else {
        panic!()
    };
    eq.mul_terms[0].2 = eq.mul_terms[0].1;
    assert!(extract(&e).is_err());
}
#[test]
fn reject_disabled_call() {
    let mut e = entries().unwrap().remove(0);
    let Opcode::Call { predicate, .. } = &mut e.bytecode.functions[0].opcodes[0] else {
        panic!()
    };
    predicate.q_c = F::zero();
    assert!(extract(&e).is_err());
}
#[test]
fn changed_constant_breaks_catalog_closure() {
    let mut items = entries().unwrap();
    let Opcode::AssertZero(eq) = &mut items[0].bytecode.functions[1].opcodes[2] else {
        panic!()
    };
    eq.q_c += F::one();
    assert!(validate(&items, 1).is_err());
}
