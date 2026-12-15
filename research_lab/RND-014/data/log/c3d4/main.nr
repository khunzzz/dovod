#[fold]
fn f0(x: Field) -> Field { x*x + 3 }
#[fold]
fn f1(x: Field) -> Field { f0(f0(x)) + 4 }
#[fold]
fn f2(x: Field) -> Field { f1(f1(x)) + 5 }
#[fold]
fn f3(x: Field) -> Field { f2(f2(x)) + 6 }
fn main(x: pub Field) -> pub Field { f3(f3(x)) + 7 }
