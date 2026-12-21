unconstrained fn copy(x: Field) -> Field {
    x
}

fn main(x: Field) -> pub Field {
    // Safety: the two other factors differ by one.
    let t = unsafe { copy(x) };
    assert((t - x) * (t * t - 1) == 0);
    assert((t - x) * (t * t - 2) == 0);
    t
}
