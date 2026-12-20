fn main(x: [Field; 2], y: [Field; 2]) -> pub Field {
    let mut xx: Field = 0;
    let mut yy: Field = 0;
    let mut xy: Field = 0;
    for i in 0..2 {
        xx = xx + x[i]*x[i];
        yy = yy + y[i]*y[i];
        xy = xy + x[i]*y[i];
    }
    xx * yy - xy * xy
}
