fn main(b: bool, x: Field, y: Field) -> pub Field {
    let t = if b { x } else { y };
    t * t
}
