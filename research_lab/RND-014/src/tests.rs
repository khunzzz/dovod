use super::*;
#[test]
fn actual_output() {
    let csv = produce().unwrap();
    assert_eq!(csv.lines().count(), 61);
    assert_eq!(csv.lines().nth(1), Some("c3d1,0,1,-1,3,1,0,1,1,1,-1"));
    assert_eq!(csv.lines().last(), Some("c11d8,8,0,7,19,256,0,1,1,1,1"));
}
#[test]
fn proof_and_mutations() {
    let mut t = build(3, 8).unwrap();
    let raw = include_bytes!("../data/wire/c3d8.bin");
    assert_eq!(check(3, 8, &t, raw).unwrap(), [5, 4]);
    for i in 0..t.len() {
        for j in 0..4 {
            t[i].weights[j] += 1;
            assert!(check(3, 8, &t, raw).is_err());
            t[i].weights[j] -= 1;
        }
    }
    t[1].squares = 1;
    assert!(check(3, 8, &t, raw).is_err());
    t[1].squares = 2;
    t[1].child = Some(1);
    assert!(check(3, 8, &t, raw).is_err());
    assert!(check(3, 8, &t[..8], raw).is_err());
}

#[test]
fn exact_shape() {
    let bytes = include_bytes!("../data/wire/c3d8.bin");
    let table = build(3, 8).unwrap();
    assert!(bind(3, 8, &table, bytes));
    let mut other = bytes.to_vec();
    other[77] ^= 1;
    assert!(!bind(3, 8, &table, &other));
    assert!(!bind(3, 8, &table, &bytes[..bytes.len() - 1]));
    let mut other = table.clone();
    other[1].add += 1;
    assert!(!bind(3, 8, &other, bytes));
}
#[test]
fn complete_dag() {
    let t = build(3, 8).unwrap();
    assert_eq!(t.len(), 9);
    assert_eq!(t[8].add, 11);
    assert_eq!(t[8].child, Some(7));
    assert_eq!(t[8].squares, 256);
    assert!(build(19, 2).is_err());
    assert!(build(3, 0).is_err());
}
