fn main(b: [bool; 8], x: Field, y: Field) -> pub Field {
    let mut m: Field = 1;
    m = m * (1 - (b[0] as Field));
    m = m * (1 - (b[1] as Field));
    m = m * (1 - (b[2] as Field));
    m = m * (1 - (b[3] as Field));
    m = m * (1 - (b[4] as Field));
    m = m * (1 - (b[5] as Field));
    m = m * (1 - (b[6] as Field));
    m = m * (1 - (b[7] as Field));
    let t = y + m * (x-y); t*t
}
