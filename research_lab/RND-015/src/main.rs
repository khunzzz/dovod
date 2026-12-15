#[cfg(test)]
mod tests;
type Map = [[i32; 5]; 2];
type Matrix = [[[i32; 2]; 2]; 2];
// Output j = c + lx*x + ly*y + qx*x^2 + qy*y^2.
// Column k stores the two coefficients of l_k + q_k*(t_k+x_k).
fn derive(f: Map) -> Matrix {
    f.map(|row| [[row[1], row[3]], [row[2], row[4]]])
}
fn valid(f: Map, m: Matrix) -> bool {
    // Check each row against the whole 3^4 grid: individual degrees <= 2.
    for x in 0..3 {
        for y in 0..3 {
            for u in 0..3 {
                for v in 0..3 {
                    for (row, [[a, b], [c, d]]) in f.into_iter().zip(m) {
                        let [e, l, r, p, q] = row;
                        let eval = |s: i32, t: i32| e + l * s + r * t + p * s * s + q * t * t;
                        if eval(u, v) - eval(x, y)
                            != (u - x) * (a + b * (x + u)) + (v - y) * (c + d * (y + v))
                        {
                            return false;
                        }
                    }
                }
            }
        }
    }
    // Determinant is bilinear in the two independent sums.
    for s in 0..=1 {
        for t in 0..=1 {
            let [[a, b], [c, d]] = m.map(|[[u, v], [w, z]]| [u + s * v, w + t * z]);
            if a * d - b * c != 1 {
                return false;
            }
        }
    }
    true
}
const INPUT: &str = include_str!("../input.csv");
fn elementary(id: &str, i: usize, values: &[i32]) -> Result<String, &'static str> {
    let f: Map = [
        values[..5].try_into().map_err(|_| "row")?,
        values[5..].try_into().map_err(|_| "row")?,
    ];
    let m = derive(f);
    if !valid(f, m) {
        return Err("identity");
    }
    let mut line = format!("{id},{i},L");
    for (n, [[l, a], [r, b]]) in m.into_iter().enumerate() {
        line.push_str(&format!(",{},{l},{a},{r},{b}", f[n][0]));
    }
    Ok(line)
}
fn produce(text: &str) -> Result<String, &'static str> {
    let mut src = text.lines();
    let mut body = String::new();
    for w in ["HH", "HK", "KH", "KK"] {
        for c in [3, 11] {
            for depth in [1usize, 3, 6, 8] {
                let id = format!("{w}_{c}_{depth}");
                let mut factors = Vec::new();
                let mut refs = Vec::new();
                for i in 0..depth + 2 {
                    let row = src
                        .next()
                        .ok_or("incomplete")?
                        .split(',')
                        .collect::<Vec<_>>();
                    if row.len() < 5 || row[0] != id || row[1] != i.to_string() {
                        return Err("index");
                    }
                    if i < depth {
                        let (a, b) = (i + 1, i + 1 + usize::from(i + 1 == depth));
                        if row[2..] != ["C", &a.to_string(), &b.to_string()] {
                            return Err("chain");
                        }
                        refs.push((a, b));
                    } else {
                        let k = if i == depth { c } else { 14 - c };
                        let expected = if w.as_bytes()[i - depth] == b'H' {
                            [0, 0, 1, 0, 0, k, -1, 0, 0, 1]
                        } else {
                            [k, 0, -1, 1, 0, 0, 1, 0, 0, 0]
                        };
                        let v = row[3..]
                            .iter()
                            .map(|s| s.parse::<i32>())
                            .collect::<Result<Vec<_>, _>>()
                            .map_err(|_| "integer")?;
                        if row[2] != "P" || v != expected {
                            return Err("leaf");
                        }
                        factors.push(v);
                    }
                }
                let [first, second] = std::thread::scope(|scope| {
                    [0usize, 1]
                        .map(|j| {
                            scope.spawn({
                                let id = &id;
                                let v = &factors[j];
                                move || (std::thread::current().id(), elementary(id, depth + j, v))
                            })
                        })
                        .map(|h| h.join())
                });
                let (t1, a) = first.map_err(|_| "worker")?;
                let (t2, b) = second.map_err(|_| "worker")?;
                if t1 == t2 {
                    return Err("thread identity");
                }
                let mut proof = vec![None; depth + 2];
                proof[depth] = Some(a?);
                proof[depth + 1] = Some(b?);
                for i in (0..depth).rev() {
                    let (left, right) = refs[i];
                    if proof[left].is_none() || proof[right].is_none() {
                        return Err("missing obligation");
                    }
                    // Matrices act on columns. B after A has certificate M_B * M_A.
                    proof[i] = Some(format!("{id},{i},M,{right},{left}"));
                }
                for entry in proof {
                    body.push_str(&entry.ok_or("unproved")?);
                    body.push('\n');
                }
            }
        }
    }
    if src.next().is_some() {
        return Err("extra");
    }
    Ok(body)
}
fn main() -> Result<(), &'static str> {
    if std::env::args_os().len() != 1 {
        return Err("frozen family only");
    }
    print!("{}", produce(INPUT)?);
    Ok(())
}
