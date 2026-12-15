#[cfg(test)]
mod tests;
#[derive(Debug, Clone, PartialEq, Eq)]
struct Node {
    add: u8,
    child: Option<u8>,
    squares: u16,
    weights: [i8; 4],
}
fn build(c: u8, d: u8) -> Result<Vec<Node>, &'static str> {
    if !matches!(c, 3 | 11) || !matches!(d, 1 | 2 | 3 | 4 | 6 | 8) {
        return Err("outside series");
    }
    Ok((0..=d)
        .map(|i| Node {
            add: c + i,
            child: i.checked_sub(1),
            squares: 1u16 << i,
            weights: if i == 0 { [1, 1, 1, -1] } else { [1, 1, 1, 1] },
        })
        .collect())
}
// Exact serialization of this closed family. No input-language parser.
fn field(out: &mut Vec<u8>, value: i16) {
    let mut word = [
        48, 100, 78, 114, 225, 49, 160, 41, 184, 80, 69, 182, 129, 129, 88, 93, 40, 51, 232, 72,
        121, 185, 112, 145, 67, 225, 245, 147, 240, 0, 0, 1u8,
    ];
    if value >= 0 {
        word.fill(0);
        word[31] = value as u8;
    } else {
        let mut carry = (-value) as u8;
        for v in word.iter_mut().rev() {
            let (next, borrow) = v.overflowing_sub(carry);
            *v = next;
            carry = u8::from(borrow);
        }
    }
    out.extend([0xc4, 32]);
    out.extend(word);
}
fn bind(c: u8, d: u8, nodes: &[Node], raw: &[u8]) -> bool {
    if !matches!(c, 3 | 11)
        || !matches!(d, 1 | 2 | 3 | 4 | 6 | 8)
        || nodes.len() != usize::from(d) + 1
    {
        return false;
    }
    let mut out = vec![3, 0x92, 0x91 + d];
    for j in 0..=d {
        let level = d - j;
        let step = &nodes[level as usize];
        if step.add != c + level || step.child != level.checked_sub(1) {
            return false;
        }
        out.push(0x96);
        if j == 0 {
            out.extend(b"\xa4main");
        } else {
            out.extend([0xa2, b'f', b'0' + level]);
        }
        out.push(if level == 0 { 0x91 } else { 0x93 });
        if level > 0 {
            for (a, b) in [(0, 2), (2, 3)] {
                out.extend(b"\x81\xa4Call\x94");
                out.extend([j + 1, 0x91, a, 0x91, b, 0x93, 0x90, 0x90]);
                field(&mut out, 1);
            }
        }
        out.extend(b"\x81\xaaAssertZero\x93");
        if level == 0 {
            out.extend([0x91, 0x93]);
            field(&mut out, -1);
            out.extend([0, 0, 0x91]);
        } else {
            out.extend([0x90, 0x92]);
        }
        out.push(0x92);
        field(&mut out, 1);
        out.push(1);
        if level > 0 {
            out.push(0x92);
            field(&mut out, -1);
            out.push(3);
        }
        field(&mut out, -i16::from(step.add));
        out.extend(if j == 0 {
            [0x90, 0x91, 0]
        } else {
            [0x91, 0, 0x90]
        });
        out.extend([0x91, 1, 0x90]);
    }
    out.push(0x90);
    out == raw
}
mod local;
use std::thread;
// The two lanes check local formal identities within ONE certificate.
// No child conclusion becomes available until the closure pass.
fn check(c: u8, d: u8, table: &[Node], raw: &[u8]) -> Result<[usize; 2], &'static str> {
    if !bind(c, d, table, raw) {
        return Err("shape");
    }
    let lanes = thread::scope(|s| {
        let jobs = [0usize, 1].map(|lane| {
            s.spawn(move || {
                let ok = (lane..table.len())
                    .step_by(2)
                    .map(|i| (i, local::identity(&table[i])))
                    .collect::<Vec<_>>();
                (thread::current().id(), ok)
            })
        });
        jobs.map(|h| h.join())
    });
    let [even, odd] = lanes;
    let (id0, left) = even.map_err(|_| "lane 0")?;
    let (id1, right) = odd.map_err(|_| "lane 1")?;
    if id0 == id1 || left.is_empty() || right.is_empty() {
        return Err("worker census");
    }
    let mut flags = vec![false; table.len()];
    for &(i, ok) in left.iter().chain(right.iter()) {
        if !ok || flags[i] {
            return Err("local proof");
        }
        flags[i] = true;
    }
    let mut last = 0u16;
    for (i, n) in table.iter().enumerate() {
        let expected = if i == 0 {
            1
        } else {
            last.checked_mul(2).ok_or("overflow")?
        };
        if !flags[i] || n.squares != expected || n.child.map(usize::from) != i.checked_sub(1) {
            return Err("dependency");
        }
        last = expected;
    }
    Ok([left.len(), right.len()])
}
macro_rules! instance {
    ($c:literal,$d:literal) => {
        (
            $c,
            $d,
            include_bytes!(concat!(
                "../data/wire/c",
                stringify!($c),
                "d",
                stringify!($d),
                ".bin"
            ))
            .as_slice(),
        )
    };
}
fn produce() -> Result<String, &'static str> {
    use std::fmt::Write;
    let mut log = String::from("id,level,func,child,add,squares,lane,a,b,c,d\n");
    let cases = [
        instance!(3, 1),
        instance!(3, 2),
        instance!(3, 3),
        instance!(3, 4),
        instance!(3, 6),
        instance!(3, 8),
        instance!(11, 1),
        instance!(11, 2),
        instance!(11, 3),
        instance!(11, 4),
        instance!(11, 6),
        instance!(11, 8),
    ];
    for (c, d, raw) in cases {
        let nodes = build(c, d)?;
        let lanes = check(c, d, &nodes, raw)?;
        if lanes.iter().sum::<usize>() != nodes.len() {
            return Err("coverage");
        }
        for (i, n) in nodes.iter().enumerate() {
            let child = n.child.map_or(-1, i16::from);
            let [a, b, e, f] = n.weights;
            writeln!(
                log,
                "c{c}d{d},{i},{},{child},{},{},{},{a},{b},{e},{f}",
                d as usize - i,
                n.add,
                n.squares,
                i % 2
            )
            .map_err(|_| "record")?;
        }
    }
    Ok(log)
}
fn main() -> Result<(), &'static str> {
    if std::env::args_os().len() != 1 {
        return Err("closed series; no inputs accepted");
    }
    print!("{}", produce()?);
    Ok(())
}
