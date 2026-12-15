use super::*;
#[test]
fn deterministic() {
    let a = prove(1).unwrap();
    assert_eq!(a, prove(2).unwrap());
    assert_eq!(a.records.len(), 30);
    assert!(prove(0).is_err());
    assert!(prove(3).is_err());
}
#[test]
fn independent_of_tag() {
    let mut e = entries().unwrap().remove(0);
    let a = extract(&e).unwrap();
    e.wire = "different".into();
    let b = extract(&e).unwrap();
    assert_eq!(a.mask, b.mask);
    assert_eq!(a.coordinates, b.coordinates);
}
#[test]
fn degree_from_expression() {
    let mut e = entries()
        .unwrap()
        .into_iter()
        .find(|x| {
            extract(x)
                .unwrap()
                .coordinates
                .iter()
                .any(|v| v.degree == 2)
        })
        .unwrap();
    let before = extract(&e).unwrap();
    let j = before
        .coordinates
        .iter()
        .position(|v| v.degree == 2)
        .unwrap();
    let Opcode::AssertZero(eq) = &mut e.bytecode.functions[0].opcodes[j] else {
        panic!()
    };
    eq.mul_terms.clear();
    let changed = extract(&e).unwrap();
    assert_eq!(changed.coordinates[j].degree, 1);
    assert_eq!(changed.coordinates[j].separating_input, Some(1));
    assert_eq!(changed.mask, before.mask);
}
#[test]
fn non_input_product_rejected() {
    let mut e = entries()
        .unwrap()
        .into_iter()
        .find(|x| {
            extract(x)
                .unwrap()
                .coordinates
                .iter()
                .any(|v| v.degree == 2)
        })
        .unwrap();
    let j = extract(&e)
        .unwrap()
        .coordinates
        .iter()
        .position(|v| v.degree == 2)
        .unwrap();
    let Opcode::AssertZero(eq) = &mut e.bytecode.functions[0].opcodes[j] else {
        panic!()
    };
    eq.mul_terms[0].1 = eq
        .linear_combinations
        .iter()
        .find(|(_, w)| w.witness_index() > 0)
        .unwrap()
        .1;
    assert!(extract(&e).is_err());
}
#[test]
fn reject_wrong_binding() {
    let mut e = entries().unwrap().remove(0);
    e.bytecode.functions[0].opcodes.swap(0, 1);
    assert!(extract(&e).is_err());
}
#[test]
fn missing_pivot_rejected() {
    let mut e = entries().unwrap().remove(0);
    let Opcode::AssertZero(eq) = &mut e.bytecode.functions[0].opcodes[0] else {
        panic!()
    };
    eq.linear_combinations.clear();
    assert!(extract(&e).is_err());
}
#[test]
fn no_argument_is_not_sampling() {
    let e = entries()
        .unwrap()
        .into_iter()
        .find(|x| {
            x.bytecode.functions[0]
                .public_parameters
                .indices()
                .is_empty()
        })
        .unwrap();
    let result = extract(&e).unwrap();
    assert_eq!(result.mask, 7);
    assert!(
        result
            .coordinates
            .iter()
            .all(|x| x.degree == 0 && x.difference.is_empty() && x.separating_input.is_none())
    );
}
