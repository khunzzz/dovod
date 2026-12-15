#[fold]
fn f0(x: Field) -> Field { x*x + 11 }
#[fold]
fn f1(x: Field) -> Field { f0(f0(x)) + 12 }
fn main(x: pub Field) -> pub Field { f1(f1(x)) + 13 }
