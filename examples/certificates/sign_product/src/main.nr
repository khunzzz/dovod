unconstrained fn representative(v: Field) -> Field {
    v
}

fn main(x: [Field; 2]) -> pub Field {
    let mut a: Field = 1;
    let mut b: Field = 1;
    for i in 0..2 {
        // Safety: the equation fixes the product of the two factors.
        let t = unsafe { representative(x[i]) };
        assert(t * t == x[i] * x[i]);
        a = a * (t + 3);
        b = b * (t - 3);
    }
    a * b
}
