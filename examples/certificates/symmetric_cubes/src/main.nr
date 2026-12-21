unconstrained fn pair(x: Field, y: Field) -> (Field, Field) {
    (x, y)
}

fn main(x: Field, y: Field) -> pub Field {
    // Safety: the sum and the product determine the sum of the cubes.
    let (a, b) = unsafe { pair(x, y) };
    assert(a + b == x + y);
    assert(a * b == x * y);
    a * a * a + b * b * b
}
