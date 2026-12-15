fn main(x: pub Field) -> pub Field {
    let v: Field = 1 * x;
    let t: Field = 1;
    (v + t) * (v + t) - 2 * v * t - t * t
}
