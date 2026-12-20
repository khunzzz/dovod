fn main(b: bool, c: bool, x: u128, y: u128, z: u128) -> pub u128 {
    if !b {
        x / z
    } else if c {
        x / y
    } else {
        z
    }
}
