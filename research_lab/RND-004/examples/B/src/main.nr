fn main(x: pub Field) -> pub Field {
    let z = (x * x);
    assert(z*z == x);
    ((((((((2 * x) + 56) * x) + 140) * x) + 56) * x) + 2)
}
