use super::*;
fn sample() -> Entry {
    let reference = catalog()
        .unwrap()
        .into_iter()
        .find(|r| r.id == "twice_3_fold")
        .unwrap();
    make_entry(reference, 256).unwrap()
}
#[test]
fn every_fixed_certificate() {
    let c = catalog().unwrap();
    assert_eq!(c.len(), 24);
    let mut n = 0;
    let mut calls = 0;
    for reference in c {
        let row = make_entry(reference, 256).unwrap();
        let proof = verify(&row).unwrap();
        assert_eq!(proof.id, row.id);
        n += proof.checks.len();
        calls += proof.checks.iter().filter(|x| x.step == "apply").count();
    }
    assert_eq!((n, calls), (102, 42));
}
#[test]
fn wrong_constant_or_interior() {
    let mut e = sample();
    e.coefficients[0][1][0] += 1;
    assert!(verify(&e).is_err());
    let mut e = sample();
    e.coefficients[0][2][1] += 1;
    assert!(verify(&e).is_err());
    let mut e = sample();
    e.coefficients[0][1].push(0);
    assert!(verify(&e).is_err());
}
#[test]
fn wrong_order_or_missing_proof() {
    let mut e = sample();
    e.trace.swap(1, 2);
    assert!(verify(&e).is_err());
    let mut e = sample();
    e.trace.pop();
    assert!(verify(&e).is_err());
    let mut e = sample();
    e.coefficients[0].remove(3);
    assert!(verify(&e).is_err());
}
#[test]
fn wrong_argument_or_predicate() {
    let mut e = sample();
    let Opcode::Call { inputs, .. } = &mut e.bytecode.functions[0].opcodes[1] else {
        panic!()
    };
    inputs[0] = acir::native_types::Witness(0);
    assert!(verify(&e).is_err());
    let mut e = sample();
    let Opcode::Call { predicate, .. } = &mut e.bytecode.functions[0].opcodes[0] else {
        panic!()
    };
    predicate.q_c = F::zero();
    assert!(verify(&e).is_err());
}
