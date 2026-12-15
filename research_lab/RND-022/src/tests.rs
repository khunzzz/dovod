use super::*;
#[test]
fn all_selected() {
    let list = actual(INPUT).unwrap();
    assert_eq!(list.len(), 20);
    assert_eq!(list.iter().map(Vec::len).sum::<usize>(), 91);
    assert_eq!(list[1], vec![F::zero()]);
}
#[test]
fn incomplete() {
    assert!(actual(&INPUT[..INPUT.len() - 1]).is_err());
}
#[test]
fn tail() {
    let mut v = INPUT.to_vec();
    v.push(1);
    assert!(actual(&v).is_err());
}
