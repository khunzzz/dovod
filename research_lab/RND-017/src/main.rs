#[cfg(test)]
mod tests;
// Constant parts of the reviewed return types, in ABI order.
fn constants(i: u8) -> Option<Vec<u128>> {
    let ascii = |s: &[u8]| s.iter().copied().map(u128::from).collect::<Vec<_>>();
    Some(match i {
        13 => {
            let mut a = ascii(b"OLET");
            a.push(0);
            a
        }
        17 => vec![(-79i8 % 6) as u8 as u128],
        32 => ascii(b"YSNEAR"),
        49 => {
            let mut a = ascii(b"RSRG");
            a.extend([
                (-1386375159i32) as u32 as u128,
                u128::from(b'B'),
                318820015,
                18669600558756424318081027371862772794,
                1,
                (-8125551272153357260i64) as u64 as u128,
                1938724158,
                u128::from(b'Y'),
            ]);
            a
        }
        _ => return None,
    })
}
// n*(t-y) = n*T - n*S - b*R' + b*R for the two copies.
// S=y+b*z, T=t+b*u, R=n*z-1, R'=n*u-1.
// Six variables, multilinear: the full Boolean cube is unisolvent here.
fn exact(w: [i32; 4]) -> bool {
    let [a, c, d, e] = w;
    for v in 0..64 {
        let [n, b, y, z, t, u] = std::array::from_fn(|i| (v >> i) & 1i32);
        let lhs = n * (t - y);
        let rhs =
            a * n * (t + b * u) + c * n * (y + b * z) + d * b * (n * u - 1) + e * b * (n * z - 1);
        if lhs != rhs {
            return false;
        }
    }
    true
}
// Only the four published layouts, not a general purpose decoder.
fn field(out: &mut Vec<u8>, v: i128) {
    out.extend([0xc4, 32]);
    let (hi, lo) = if v >= 0 {
        (0u128, v as u128)
    } else {
        let (l, borrow) = 0x2833e84879b9709143e1f593f0000001u128.overflowing_sub(v.unsigned_abs());
        (
            0x30644e72e131a029b85045b68181585du128 - u128::from(borrow),
            l,
        )
    };
    out.extend(hi.to_be_bytes());
    out.extend(lo.to_be_bytes());
}
fn expr(out: &mut Vec<u8>, mul: bool, linear: &[(i128, u8)], k: i128) {
    out.extend(b"\x81\xaaAssertZero\x93");
    if mul {
        out.extend([0x91, 0x93]);
        field(out, 1);
        out.extend([if linear.is_empty() { 4 } else { 2 }, 12]);
    } else {
        out.push(0x90);
    }
    out.push(0x90 + linear.len() as u8);
    for &(c, j) in linear {
        out.push(0x92);
        field(out, c);
        out.push(j);
    }
    field(out, k);
}
fn range(out: &mut Vec<u8>, w: u8, n: u8) {
    out.extend(b"\x81\xb0BlackBoxFuncCall\x81\xa5RANGE\x92\x81\xa7Witness");
    out.push(w);
    if n > 127 {
        out.push(0xcc);
    }
    out.push(n);
}
fn bind(id: u8, raw: &[u8]) -> bool {
    let Some(values) = constants(id) else {
        return false;
    };
    let mut buf = b"\x03\x92\x91\x96\xa4main".to_vec();
    buf.push(if id == 17 { 0x91 } else { 0x9c });
    let first = match id {
        13 => {
            for (w, n) in [(2, 1), (3, 32), (4, 128)] {
                range(&mut buf, w, n);
            }
            buf.extend(b"\x81\xabBrilligCall\x94\x00\x91\x81\xa6Single\x93\x90\x91\x92");
            field(&mut buf, 1);
            buf.push(4);
            field(&mut buf, 0);
            buf.extend(b"\x91\x81\xa6Simple\x0c\x93\x90\x90");
            field(&mut buf, 1);
            expr(&mut buf, true, &[], -1);
            expr(&mut buf, true, &[(1, 5)], 0);
            expr(&mut buf, false, &[(-1, 2), (1, 6)], 0);
            7
        }
        17 => 0,
        32 => {
            for w in 3..8 {
                range(&mut buf, w, 1);
            }
            8
        }
        49 => 1,
        _ => return false,
    };
    for (j, value) in values.iter().enumerate() {
        expr(&mut buf, false, &[(1, first + j as u8)], -(*value as i128));
    }
    match id {
        13 => buf.extend([0x90, 0x95, 0, 1, 2, 3, 4, 0x97, 5, 6, 7, 8, 9, 10, 11, 0x90]),
        17 => buf.extend([0x90, 0x90, 0x91, 0, 0x90, 0x90]),
        32 => {
            buf.extend(b"\x81\xaaMemoryInit\x93\x00\x91\x03\x81\xa8CallData\x01");
            buf.extend([
                0x95, 3, 4, 5, 6, 7, 0x93, 0, 1, 2, 0x96, 8, 9, 10, 11, 12, 13, 0x90, 0x90,
            ]);
        }
        49 => {
            buf.extend([0x91, 0, 0x90, 0x9c]);
            buf.extend(1..=12);
            buf.extend([0x90, 0x90]);
        }
        _ => return false,
    }
    // The execution hint is not a premise of the uniqueness proof. Its bytes
    // are fixed separately by the independent archive checker.
    if id == 13 {
        raw.len() == 1482 && buf.len() == 1036 && raw.starts_with(&buf)
    } else {
        raw == buf
    }
}
fn produce() -> Result<String, &'static str> {
    use std::fmt::Write;
    let items: [(u8, u8, &[u8]); 4] = [
        (13, 5, include_bytes!("../data/13/raw.bin")),
        (17, 0, include_bytes!("../data/17/raw.bin")),
        (32, 8, include_bytes!("../extra/raw.bin")),
        (49, 1, include_bytes!("../data/49/raw.bin")),
    ];
    let mut log = String::new();
    for (i, start, b) in items {
        if !bind(i, b) {
            return Err("wrong stored object");
        }
        let mut j = 0;
        if i == 13 {
            if !exact([1, -1, -1, 1]) {
                return Err("identity");
            }
            log.push_str("13,0,5,quotient,-\n13,1,6,bool_copy,-\n");
            j = 2;
        }
        for v in constants(i).ok_or("unknown case")? {
            writeln!(log, "{i},{j},{},constant,{v}", start + j).map_err(|_| "write")?;
            j += 1;
        }
    }
    Ok(log)
}
fn main() -> Result<(), &'static str> {
    if std::env::args_os().len() != 1 {
        return Err("fixed data only");
    }
    print!("{}", produce()?);
    Ok(())
}
