#[cfg(test)]
mod tests;
type Poly = Vec<i128>;
fn reduce(f: &[i128], m: usize) -> Poly {
    let mut h = vec![0; m + 1];
    for (k, &v) in f.iter().enumerate() {
        h[if k == 0 { 0 } else { 1 + (k - 1) % m }] += v;
    }
    h
}
fn expected(m: usize, j: usize, sym: bool) -> Poly {
    let mut h = vec![0; j + 1];
    if sym {
        let mut a = 1i128;
        for k in 0..=2 * j {
            if k % 2 == 0 {
                h[k / 2] = 2 * a;
            }
            a = a * (2 * j - k) as i128 / (k + 1) as i128;
        }
    } else {
        h[j] = 1;
    }
    reduce(&h, m)
}
const INPUT: &str = include_str!("../input.csv");
type R<T> = Result<T, &'static str>;
fn add(x: &mut Poly, y: &[i128], v: i128) {
    if x.len() < y.len() {
        x.resize(y.len(), 0)
    }
    for (a, &b) in x.iter_mut().zip(y) {
        *a += v * b;
    }
}
fn trim(x: &mut Poly) {
    while x.last() == Some(&0) {
        x.pop();
    }
}
fn terms<const N: usize>(s: &str) -> R<Vec<[i128; N]>> {
    if s.is_empty() {
        return Ok(vec![]);
    }
    s.split('+')
        .map(|t| {
            let a: Vec<i128> = t
                .split(':')
                .map(|v| v.parse().map_err(|_| "number"))
                .collect::<R<_>>()?;
            a.try_into().map_err(|_| "arity")
        })
        .collect()
}
fn prove(s: &str) -> R<String> {
    let [id, digest, body]: [&str; 3] = s
        .split(',')
        .collect::<Vec<_>>()
        .try_into()
        .map_err(|_| "row")?;
    if digest.len() != 64 || !digest.bytes().all(|v| v.is_ascii_hexdigit()) {
        return Err("digest");
    }
    let ["a", g, n, f, j]: [&str; 5] = id
        .split('_')
        .collect::<Vec<_>>()
        .try_into()
        .map_err(|_| "key")?
    else {
        return Err("family");
    };
    let n: usize = n.parse().map_err(|_| "n")?;
    let j: usize = j.parse().map_err(|_| "j")?;
    if !matches!((g, n), ("I", 2 | 5 | 7) | ("II", 2 | 4 | 8))
        || !matches!(j, 1 | 2 | 4 | 8 | 16)
        || !matches!(f, "mono" | "sym")
    {
        return Err("scope");
    }
    let first = g == "I";
    let m = if first { 2 * n - 1 } else { n };
    let period = if first { m } else { 2 * m };
    let root = if first { 0 } else { 1 };
    let output = root + 1;
    let mut w: [Option<Poly>; 16] = std::array::from_fn(|_| None);
    w[root] = Some(vec![0, 1]);
    let mut guards = 0;
    let mut count = 0;
    for eq in body.split(';') {
        let [a, b, c]: [&str; 3] = eq
            .split('/')
            .collect::<Vec<_>>()
            .try_into()
            .map_err(|_| "equation")?;
        let mut rhs = vec![c.parse().map_err(|_| "constant")?];
        let mut target = None;
        for [v, i, k] in terms::<3>(a)? {
            let l = w.get(i as usize).and_then(Option::as_ref).ok_or("left")?;
            let r = w.get(k as usize).and_then(Option::as_ref).ok_or("right")?;
            let mut xy = vec![0; l.len() + r.len()];
            for (u, &x) in l.iter().enumerate() {
                for (q, &y) in r.iter().enumerate() {
                    xy[u + q] += v * x * y;
                }
            }
            add(&mut rhs, &xy, 1);
        }
        for [v, i] in terms::<2>(b)? {
            let ix = i as usize;
            if let Some(expr) = w.get(ix).ok_or("index")? {
                add(&mut rhs, expr, v)
            } else if !matches!(v, -1 | 1) || target.replace((ix, v)).is_some() {
                return Err("not a definition");
            }
        }
        trim(&mut rhs);
        count += 1;
        if let Some((ix, v)) = target {
            for k in &mut rhs {
                *k *= -v;
            }
            w[ix] = Some(rhs)
        } else {
            let mut goal = vec![0; period + 2];
            goal[1] = -1;
            goal[period + 1] = 1;
            if rhs != goal {
                return Err("guard");
            }
            guards += 1;
        }
    }
    if guards != 1 || w.iter().flatten().count() != count {
        return Err("coverage");
    }
    if !first && w[0].as_deref() != Some(&[0, 0, 1][..]) {
        return Err("public map");
    }
    let y = reduce(w[output].as_ref().ok_or("output")?, period);
    let h = expected(m, j, f == "sym");
    for (k, &v) in y.iter().enumerate() {
        let want = if first {
            h[k]
        } else if k % 2 == 0 {
            h[k / 2]
        } else {
            0
        };
        if v != want {
            return Err("public coefficients");
        }
    }
    let coeff = h
        .iter()
        .map(ToString::to_string)
        .collect::<Vec<_>>()
        .join(":");
    Ok(format!("{id},{m},{count},{guards},{coeff}"))
}
fn produce(text: &str) -> R<String> {
    let mut ids = vec![];
    for (g, ns) in [("I", [2, 5, 7]), ("II", [2, 4, 8])] {
        for t in ns {
            for h in ["mono", "sym"] {
                for j in [1, 2, 4, 8, 16] {
                    ids.push(format!("a_{g}_{t}_{h}_{j}"))
                }
            }
        }
    }
    ids.sort();
    let lines: Vec<_> = text.lines().collect();
    if lines.len() != ids.len()
        || !lines
            .iter()
            .zip(&ids)
            .all(|(s, id)| s.split(',').next() == Some(id.as_str()))
    {
        return Err("ordered keys");
    }
    let mut rows = std::thread::scope(|scope| {
        let worker = |lane: usize| -> R<Vec<_>> {
            lines
                .iter()
                .enumerate()
                .skip(lane)
                .step_by(2)
                .map(|(i, s)| prove(s).map(|q| (i, q)))
                .collect()
        };
        let a = scope.spawn(move || worker(0));
        let b = scope.spawn(move || worker(1));
        let mut a = a.join().map_err(|_| "worker A")??;
        a.extend(b.join().map_err(|_| "worker B")??);
        Ok::<_, &'static str>(a)
    })?;
    rows.sort_by_key(|r| r.0);
    Ok(rows.into_iter().map(|r| r.1 + "\n").collect())
}
fn main() -> R<()> {
    if std::env::args_os().len() != 1 {
        return Err("fixed data only");
    }
    print!("{}", produce(INPUT)?);
    Ok(())
}
