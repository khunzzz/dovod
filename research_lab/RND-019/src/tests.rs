use super::*;
#[test]
fn generating_function() {
    let a = vec![(1, 1), (1, 2), (0, 1)];
    assert_eq!(values(&a).unwrap(), [0, 1, 3, 2]);
    assert!(values(&[(0, 0)]).is_err());
    assert!(values(&[]).is_err());
}
#[test]
fn ordering() {
    let rows = TABLE.lines().collect::<Vec<_>>();
    assert!(collect(&rows).is_ok());
    assert!(collect(&rows[1..]).is_err());
    let mut bad = rows.clone();
    bad.swap(0, 1);
    assert!(collect(&bad).is_err());
}
#[test]
fn exact_sets() {
    let (a, b) = collect(&TABLE.lines().collect::<Vec<_>>()).unwrap();
    assert_eq!(a.len(), 72);
    assert_eq!(b.len(), 72);
    assert_eq!(a.iter().map(|(x, y)| x + y).sum::<u128>(), 108);
    assert_eq!(b.iter().map(|(x, y)| x + y).sum::<u128>(), 102);
}
