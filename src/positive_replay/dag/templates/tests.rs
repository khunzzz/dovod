use super::*;
#[test]
fn exact_replay() {
    let old = super::super::build(1).unwrap();
    let (t, i) = pack(&old.rules).unwrap();
    assert!(t.len() < old.rules.len());
    check(&t, &i, &old.rules, 1).unwrap();
    check(&t, &i, &old.rules, 2).unwrap();
    let serial = encode(super::super::build(1).unwrap(), 1).unwrap();
    let parallel = encode(super::super::build(2).unwrap(), 2).unwrap();
    assert_eq!(serial, parallel);
    assert!(check(&t, &i, &old.rules, 0).is_err());
}
#[test]
fn wrong_value() {
    let raw = super::super::build(1).unwrap();
    let (t, mut i) = pack(&raw.rules).unwrap();
    i[0].1[0] += 1;
    assert!(check(&t, &i, &raw.rules, 1).is_err());
}
#[test]
fn self_link() {
    let raw = super::super::build(1).unwrap();
    let (t, mut i) = pack(&raw.rules).unwrap();
    let k = i.iter().position(|p| !p.2.is_empty()).unwrap();
    i[k].2[0] = k;
    assert!(check(&t, &i, &raw.rules, 2).is_err());
}
#[test]
fn trailing() {
    let raw = super::super::build(1).unwrap();
    let (t, mut i) = pack(&raw.rules).unwrap();
    i[0].1.push(0);
    assert!(check(&t, &i, &raw.rules, 1).is_err());
}
#[test]
fn truncated() {
    let raw = super::super::build(1).unwrap();
    let (t, mut i) = pack(&raw.rules).unwrap();
    i.pop();
    assert!(check(&t, &i, &raw.rules, 2).is_err());
}
