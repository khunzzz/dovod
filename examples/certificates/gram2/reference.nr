fn main(x: [Field; 2], y: [Field; 2]) -> pub Field {
    (x[0]*y[1] - x[1]*y[0]) * (x[0]*y[1] - x[1]*y[0])
}
