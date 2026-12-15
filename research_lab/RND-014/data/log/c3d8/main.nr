#[fold]
fn f0(x: Field) -> Field { x*x + 3 }
#[fold]
fn f1(x: Field) -> Field { f0(f0(x)) + 4 }
#[fold]
fn f2(x: Field) -> Field { f1(f1(x)) + 5 }
#[fold]
fn f3(x: Field) -> Field { f2(f2(x)) + 6 }
#[fold]
fn f4(x: Field) -> Field { f3(f3(x)) + 7 }
#[fold]
fn f5(x: Field) -> Field { f4(f4(x)) + 8 }
#[fold]
fn f6(x: Field) -> Field { f5(f5(x)) + 9 }
#[fold]
fn f7(x: Field) -> Field { f6(f6(x)) + 10 }
fn main(x: pub Field) -> pub Field { f7(f7(x)) + 11 }
