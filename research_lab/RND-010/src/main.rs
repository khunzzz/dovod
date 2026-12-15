use ark_bn254::Fr as F;
use ark_ff::{Field, PrimeField};
use std::{
    hint::black_box,
    io::{self, BufRead, Write},
    thread,
    time::Instant,
};
type Vector = [F; 5];
fn nodes() -> Vector {
    [F::from(0), F::from(1), F::from(2), -F::from(1), -F::from(2)]
}
struct Table {
    exps: Vec<usize>,
    inverse: Vec<Vec<F>>,
    points: Vector,
}
impl Table {
    fn prepare(xs: &Vector, e: &[usize]) -> Option<Self> {
        let n = e.len();
        let zero = F::from(0);
        let mut a = vec![vec![zero; 2 * n]; n];
        for i in 0..n {
            for (j, &power) in e.iter().enumerate() {
                a[i][j] = xs[i].pow([power as u64]);
            }
            a[i][n + i] = F::from(1);
        }
        for k in 0..n {
            let r = (k..n).find(|&i| a[i][k] != zero)?;
            a.swap(k, r);
            let inv = a[k][k].inverse()?;
            for v in &mut a[k] {
                *v *= inv;
            }
            let pivot = a[k].clone();
            for (i, row) in a.iter_mut().enumerate() {
                if i != k {
                    let b = row[k];
                    for (v, &p) in row.iter_mut().zip(&pivot) {
                        *v -= p * b;
                    }
                }
            }
        }
        Some(Self {
            exps: e.to_vec(),
            inverse: a.iter().map(|r| r[n..].to_vec()).collect(),
            points: *xs,
        })
    }
    fn apply(&self, y: Vector) -> Vector {
        let mut v = [F::from(0); 5];
        for (&power, row) in self.exps.iter().zip(&self.inverse) {
            v[power] = row.iter().zip(y.iter()).map(|(a, b)| *a * *b).sum();
        }
        v
    }
}
fn tables() -> Vec<Table> {
    let bases: &[&[usize]] = &[
        &[0, 1, 2, 3, 4],
        &[0, 1, 2, 4],
        &[0, 2],
        &[0, 1, 2],
        &[0, 2, 4],
        &[0, 1],
    ];
    bases
        .iter()
        .map(|e| Table::prepare(&nodes(), e).unwrap())
        .collect()
}
#[derive(Clone, Copy)]
struct Row {
    role: &'static str,
    c: F,
    degree: usize,
    sparse: usize,
    answer: Vector,
}
fn load() -> Vec<Row> {
    include_str!("../records.csv")
        .lines()
        .map(|line| {
            let s: Vec<_> = line.split(',').collect();
            assert_eq!(s.len(), 10);
            let role = s[3];
            let (degree, sparse) = match role {
                "twice" | "inner" => (0, 4),
                "shift" => (5, 5),
                "parallel" | "right" => (3, 3),
                "one" | "nested" | "f" | "g" => (3, 2),
                _ => panic!(),
            };
            Row {
                role,
                c: F::from(s[4].parse::<u64>().unwrap()),
                degree,
                sparse,
                answer: std::array::from_fn(|i| F::from(s[i + 5].parse::<u64>().unwrap())),
            }
        })
        .collect()
}
fn unique(rows: &[Row]) -> Vec<Row> {
    let mut out: Vec<Row> = vec![];
    for r in rows {
        if !out.iter().any(|s| s.answer == r.answer) {
            out.push(*r)
        }
    }
    out
}
fn eval(role: &str, c: F, x: F) -> F {
    let one = F::from(1);
    let f = |u: F| u.square() + c;
    match role {
        "f" => f(x),
        "one" => f(x) + one,
        "g" => f(x) + F::from(2),
        "nested" => f(x) + F::from(3),
        "parallel" => f(x) + f(x + one),
        "shift" => x + one,
        "right" => f(x + one),
        "twice" => f(f(x)) + one,
        "inner" => f(f(x)),
        _ => unreachable!(),
    }
}
fn index(r: &Row, m: usize) -> usize {
    [0, 1, r.degree, r.sparse][m]
}
#[inline(never)]
fn recover(r: &Row, m: usize, ts: &[Table]) -> Vector {
    let t = &ts[index(r, m)];
    let mut y = [F::from(0); 5];
    for (v, &x) in y.iter_mut().zip(t.points.iter()).take(t.exps.len()) {
        *v = eval(r.role, r.c, x)
    }
    t.apply(y)
}
fn verify_range(
    rows: &[Row],
    ts: &[Table],
    m: usize,
    range: std::ops::Range<usize>,
) -> (usize, usize) {
    let (mut checked, mut probes) = (0, 0);
    for i in range {
        let r = black_box(&rows[i % rows.len()]);
        let a = black_box(recover(r, m, ts));
        assert_eq!(a, r.answer);
        checked += 1;
        probes += ts[index(r, m)].exps.len();
    }
    (checked, probes)
}
fn main() {
    let all = load();
    let distinct = unique(&all);
    assert_eq!((all.len(), distinct.len()), (132, 39));
    let ts = tables();
    if std::env::args().nth(1).as_deref() == Some("dump") {
        for (i, r) in all.iter().enumerate() {
            for m in 0..4 {
                let a = recover(r, m, &ts);
                assert_eq!(a, r.answer);
                print!("{i},{m},{}", ts[index(r, m)].exps.len());
                for x in a {
                    let limbs = x.into_bigint().0;
                    assert_eq!(limbs[1..], [0; 3]);
                    print!(",{}", limbs[0]);
                }
                println!();
            }
        }
        return;
    }
    let cpus = thread::available_parallelism().unwrap().get();
    for line in io::stdin().lock().lines() {
        let s = line.unwrap();
        let q: Vec<i32> = s.split(',').map(|v| v.parse().unwrap()).collect();
        let [_, n, k, m, w] = q[..] else { panic!() };
        assert!(
            matches!(n, 39 | 132)
                && matches!(k, 1 | 256)
                && (0..4).contains(&m)
                && matches!(w, 1 | 2)
        );
        let rows = if n == 39 { &distinct } else { &all };
        let end = (n * k) as usize;
        let work = |range| verify_range(rows, &ts, m as usize, range);
        let start = Instant::now();
        let (checked, probes) = if w == 1 {
            work(0..end)
        } else {
            thread::scope(|scope| {
                let a = scope.spawn(|| work(0..end / 2));
                let b = scope.spawn(|| work(end / 2..end));
                let (a, b) = (a.join().unwrap(), b.join().unwrap());
                (a.0 + b.0, a.1 + b.1)
            })
        };
        let ns = start.elapsed().as_nanos();
        println!("{s},{ns},{checked},{probes},{cpus}");
        io::stdout().flush().unwrap();
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn real_coordinates() {
        let rows = load();
        assert_eq!(rows.len(), 132);
        assert_eq!(unique(&rows).len(), 39);
        let t = tables();
        for mode in 0..4 {
            for r in &rows {
                assert_eq!(recover(r, mode, &t), r.answer);
            }
        }
    }
    #[test]
    fn singular() {
        let xs = [F::from(1), -F::from(1), F::from(2), -F::from(2), F::from(0)];
        assert!(Table::prepare(&xs, &[0, 1, 2, 4]).is_none());
        assert!(Table::prepare(&xs, &[0, 2, 4]).is_none());
    }
    #[test]
    fn wrong_hint() {
        let t = tables();
        let rows = load();
        let mut r = *rows.iter().find(|r| r.role == "twice").unwrap();
        r.sparse = 2;
        assert_ne!(recover(&r, 3, &t), r.answer);
    }
    #[test]
    fn outside() {
        let t = tables();
        let mut y = [F::from(0); 5];
        for (j, x) in nodes().iter().enumerate() {
            y[j] = *x * *x * *x;
        }
        let a = t[1].apply(y);
        assert_ne!(a, t[0].apply(y));
        assert_eq!(a[3], F::from(0));
        assert_eq!(t[0].apply(y)[3], F::from(1));
    }
}
