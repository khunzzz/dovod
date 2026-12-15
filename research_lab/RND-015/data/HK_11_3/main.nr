#[fold]
fn a(x: Field, y: Field) -> (Field, Field) { (y,y*y+11-x) }
#[fold]
fn b(x: Field, y: Field) -> (Field, Field) { (x*x+3-y,x) }
#[fold]
fn f1(x: Field, y: Field) -> (Field, Field) { let (u,v)=a(x,y); b(u,v) }
#[fold]
fn f2(x: Field, y: Field) -> (Field, Field) { let (u,v)=f1(x,y); f1(u,v) }
fn main(x: pub Field, y: pub Field) -> pub (Field, Field) { let (u,v)=f2(x,y); f2(u,v) }
