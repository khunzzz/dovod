"""A family of full-rank affine systems for the positive comparison."""
import struct

SIZES = (2, 3, 4, 8, 16, 32)


def sources(n):
    """The hint provides one solution. Only assertions constrain its values."""
    if n not in SIZES:
        raise ValueError(n)

    def equations(a):
        total = ' + '.join(f'{a}[{j}]' for j in range(n))
        return '\n'.join(
            f'    assert({total} + {a}[{i}] == {n + 1} * x + {n * (n - 1) // 2 + i});'
            for i in range(n)
        )

    values = ', '.join(f'x + {i}' for i in range(n))
    direct = f'''unconstrained fn hint(x: Field) -> [Field; {n}] {{
    [{values}]
}}
fn main(x: pub Field) -> pub Field {{
    // Safety: the equations below uniquely determine all components.
    let a = unsafe {{ hint(x) }};
{equations("a")}
    a[0]
}}
'''
    pair = f'''fn main(x: pub Field, a: [Field; {n}], b: [Field; {n}]) {{
{equations("a")}
{equations("b")}
    // Safety: this records the assertion for formal verification.
    unsafe {{ verify_assert(a[0] == b[0]); }}
}}
unconstrained fn verify_assert(b: bool) {{ assert(b); }}
'''
    return direct, pair


def r1cs(n, prime):
    """Wire order is 1, a[0], x, a[1], ..., a[n-1]."""
    if n not in SIZES:
        raise ValueError(n)

    terms = [([(1 if j == 0 else j + 2, 2 if i == j else 1) for j in range(n)],
              [(0, n * (n - 1) // 2 + i), (2, n + 1)]) for i in range(n)]
    return encode_rows(terms, prime)


def encode_rows(terms, prime):
    """n affine equations on n unknowns. Multiply each left side by 1."""
    n = len(terms)

    def section(tag, data):
        return struct.pack('<IQ', tag, len(data)) + data

    def lc(terms):
        return struct.pack('<I', len(terms)) + b''.join(
            struct.pack('<I', w) + coeff.to_bytes(32, 'little') for w, coeff in terms)

    wires = n + 2
    header = struct.pack('<I32sIIIIQI', 32, prime.to_bytes(32, 'little'), wires, 1, 1, 0,
                         wires, n)
    rows = bytearray()
    for left, right in terms:
        rows += lc(left)
        rows += lc([(0, 1)])
        rows += lc(right)
    labels = b''.join(struct.pack('<Q', w) for w in range(wires))
    return (struct.pack('<4sII', b'r1cs', 1, 3) + section(1, header)
            + section(2, rows) + section(3, labels))
