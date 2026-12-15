use super::*;
#[test]
fn inverse_certificate() {
    let w = [1, -1, -1, 1];
    assert!(exact(w));
    for j in 0..4 {
        let mut v = w;
        v[j] = 0;
        assert!(!exact(v));
    }
}
#[test]
fn bound_output() {
    let text = produce().unwrap();
    assert_eq!(text.lines().count(), 26);
    assert_eq!(text.lines().next(), Some("13,0,5,quotient,-"));
    assert_eq!(text.lines().last(), Some("49,11,12,constant,89"));
    assert!(bind(17, include_bytes!("../data/17/raw.bin")));
    let mut altered = include_bytes!("../data/17/raw.bin").to_vec();
    altered[22] ^= 1;
    assert!(!bind(17, &altered));
    assert!(!bind(13, include_bytes!("../data/17/raw.bin")));
}
#[test]
fn sign_and_bytes() {
    let v = constants(49).unwrap();
    assert_eq!(v[4], 2908592137);
    assert_eq!(v[9], 10321192801556194356);
    assert_eq!(constants(17).unwrap(), vec![255]);
    assert_eq!(constants(32).unwrap(), b"YSNEAR".map(u128::from));
    assert_eq!(constants(13).unwrap(), vec![79, 76, 69, 84, 0]);
    assert!(constants(12).is_none());
}
