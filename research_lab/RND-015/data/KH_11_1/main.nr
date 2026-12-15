#[fold]
fn a(x: Field, y: Field) -> (Field, Field) { (x*x+11-y,x) }
#[fold]
fn b(x: Field, y: Field) -> (Field, Field) { (y,y*y+3-x) }
fn main(x: pub Field, y: pub Field) -> pub (Field, Field) { let (u,v)=a(x,y); b(u,v) }
