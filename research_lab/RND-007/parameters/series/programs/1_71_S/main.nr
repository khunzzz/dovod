fn main(x: pub Field) -> pub Field {
    let v: Field = 2 * x;
    let t: Field = 72;
    (v + t) * (v + t) - 2 * v * t - t * t
}
