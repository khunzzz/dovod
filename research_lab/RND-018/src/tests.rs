use super::*;
#[test]
fn first_case() {
    let row = INPUT.lines().next().unwrap();
    let f = prove(row).unwrap();
    assert_eq!(f, "a_II_2_mono_1,2,4,1,0:1:0");
}
#[test]
fn reject_wrong() {
    let row = INPUT.lines().next().unwrap();
    assert!(prove(&row.replace("a_II_2_mono_1,", "a_II_2_mono_2,")).is_err());
    assert!(prove(&row.replace("1:1:1/", "2:1:1/")).is_err());
    assert!(prove(&format!("{row};")).is_err());
}
#[test]
fn complete() {
    let a = produce(INPUT).unwrap();
    assert_eq!(a.lines().count(), 60);
    assert!(produce(&INPUT.lines().skip(1).collect::<Vec<_>>().join("\n")).is_err());
    assert!(produce(&INPUT.lines().rev().collect::<Vec<_>>().join("\n")).is_err());
}
#[test]
fn fold_positive() {
    assert_eq!(reduce(&[1, 2, 3, 4, 5, 6, 7], 3), vec![1, 7, 9, 11]);
    assert_eq!(reduce(&[0, 0, 0, 0, 1], 3), vec![0, 1, 0, 0]);
}
#[test]
fn binomial() {
    assert_eq!(expected(3, 4, true), vec![2, 58, 140, 56]);
    assert_eq!(expected(2, 16, false), vec![0, 0, 1]);
}
