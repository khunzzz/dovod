unconstrained fn pick(x: Field) -> Field {
    x
}

#[fold]
fn pair(x: Field) -> (Field, Field) {
    // Safety: оба допустимых значения t дают один и тот же результат в main.
    let t = unsafe { pick(x) };
    assert((t - x) * (t - x - 1) == 0);
    (x + t * t * t, t)
}

fn main(x: Field) -> pub Field {
    let (u, t) = pair(x);
    u - t * t * t
}
