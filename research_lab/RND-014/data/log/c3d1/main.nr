#[fold]
fn f0(x: Field) -> Field { x*x + 3 }
fn main(x: pub Field) -> pub Field { f0(f0(x)) + 4 }
