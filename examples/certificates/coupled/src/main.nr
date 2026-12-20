unconstrained fn split(x: Field) -> (Field, Field, Field) {
    (x, x + 1, x - 1)
}

fn main(x: Field) -> pub Field {
    // Safety: эти три уравнения однозначно задают a, b и c.
    let (a, b, c) = unsafe { split(x) };
    assert(2 * a + b + c == 4 * x);
    assert(a + 2 * b + c == 4 * x + 1);
    assert(a + b + 2 * c == 4 * x - 1);
    a
}
