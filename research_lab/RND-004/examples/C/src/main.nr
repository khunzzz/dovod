fn main(x: pub Field) -> pub Field {
    let z = (x * x);
    assert(z*z == x);
    ((((((56 * x) + 140) * x) + 58) * x) + 2)
}
