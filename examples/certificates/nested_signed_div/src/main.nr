fn main(b: bool, c: bool, x: i32, y: i32, z: i32) -> pub i32 {
    if b {
        if c { x / y } else { z }
    } else {
        x / z
    }
}
