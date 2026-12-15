#[fold]
fn a(x: Field, y: Field) -> (Field, Field) { (y,y*y+11-x) }
#[fold]
fn b(x: Field, y: Field) -> (Field, Field) { (x*x+3-y,x) }
fn main(x: pub Field, y: pub Field) -> pub (Field, Field) { let (u,v)=a(x,y); b(u,v) }
