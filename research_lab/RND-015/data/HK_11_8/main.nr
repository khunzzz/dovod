#[fold]
fn a(x: Field, y: Field) -> (Field, Field) { (y,y*y+11-x) }
#[fold]
fn b(x: Field, y: Field) -> (Field, Field) { (x*x+3-y,x) }
#[fold]
fn f1(x: Field, y: Field) -> (Field, Field) { let (u,v)=a(x,y); b(u,v) }
#[fold]
fn f2(x: Field, y: Field) -> (Field, Field) { let (u,v)=f1(x,y); f1(u,v) }
#[fold]
fn f3(x: Field, y: Field) -> (Field, Field) { let (u,v)=f2(x,y); f2(u,v) }
#[fold]
fn f4(x: Field, y: Field) -> (Field, Field) { let (u,v)=f3(x,y); f3(u,v) }
#[fold]
fn f5(x: Field, y: Field) -> (Field, Field) { let (u,v)=f4(x,y); f4(u,v) }
#[fold]
fn f6(x: Field, y: Field) -> (Field, Field) { let (u,v)=f5(x,y); f5(u,v) }
#[fold]
fn f7(x: Field, y: Field) -> (Field, Field) { let (u,v)=f6(x,y); f6(u,v) }
fn main(x: pub Field, y: pub Field) -> pub (Field, Field) { let (u,v)=f7(x,y); f7(u,v) }
