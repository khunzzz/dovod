#[test]
fn shift(a: u8, b: u8) {
    let x = a as Field;
    let t = b as Field;
    let y = (x+t)*(x+t) - 2*x*t - t*t;
    assert_eq(y,x*x);
}
