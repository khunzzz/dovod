fn main(i: u32, j: pub u32) -> pub u32 {
    assert(i < 2);
    assert(j < 2);
    let mut a: [u32; 2] = [0, 1];
    a[i] = i;
    a[j]
}
