use super::*;
#[test]
fn product_order_and_binding() {
    let receipt = produce(INPUT).unwrap();
    assert_eq!(receipt.lines().count(), 208);
    assert_eq!(receipt.lines().next(), Some("HH_3_1,0,M,2,1"));
    assert!(produce(&INPUT.replacen("C,1,2", "C,2,1", 1)).is_err());
    assert!(produce(&INPUT.replacen("C,1,2", "C,0,1", 1)).is_err());
    assert!(produce(&INPUT.replacen("HH_3_1", "KH_3_1", 1)).is_err());
    assert!(produce(&INPUT.replacen("3,-1,0,0,1", "4,-1,0,0,1", 1)).is_err());
    assert!(produce(&INPUT.lines().skip(1).collect::<Vec<_>>().join("\n")).is_err());
    assert!(produce(&(INPUT.to_owned() + INPUT)).is_err());
}
#[test]
fn exact_matrix() {
    let f = [[0, 0, 1, 0, 0], [3, -1, 0, 0, 1]];
    let m = derive(f);
    assert!(valid(f, m));
    for i in 0..2 {
        for j in 0..2 {
            for k in 0..2 {
                let mut bad = m;
                bad[i][j][k] += 1;
                assert!(!valid(f, bad));
            }
        }
    }
    let flat = [[0, 1, 0, 0, 0], [0, 1, 0, 0, 0]];
    assert!(!valid(flat, derive(flat)));
    let unit = [[0, 1, 0, 0, 0], [0, 0, 1, 0, 0]];
    assert!(valid(unit, derive(unit)));
}
#[test]
fn derive_from_coefficients() {
    // Each output row is (constant, x, y, x^2, y^2).
    let a = derive([[0, 0, 1, 0, 0], [3, -1, 0, 0, 1]]);
    assert_eq!(a, [[[0, 0], [1, 0]], [[-1, 0], [0, 1]]]);
    let b = derive([[11, 0, -1, 1, 0], [0, 1, 0, 0, 0]]);
    assert_eq!(b, [[[0, 1], [-1, 0]], [[1, 0], [0, 0]]]);
}
