"""One positive property of unsigned division on three representations."""
import struct

from compare import P

WIDTHS = (8, 16, 32, 64)


def equations(n):
    if n not in WIDTHS:
        raise ValueError('unsupported division width')
    # Wires 1,2 are q,r. 3,4 are the shared x,d. 5 is s=d-r-1.
    # Every integer has a binary decomposition of width n.
    one = [(0, 1)]
    for w in range(1, 6):
        bits = [6 + (w - 1) * n + i for i in range(n)]
        for bit in bits:
            yield [(bit, 1)], [(bit, 1)], [(bit, 1)]
        yield [(b, 1 << i) for i, b in enumerate(bits)], one, [(w, 1)]
    yield [(1, 1)], [(4, 1)], [(3, 1), (2, -1)]
    yield [(2, 1), (5, 1), (0, 1)], one, [(4, 1)]


def encoded(n):
    def section(tag, data):
        return struct.pack('<IQ', tag, len(data)) + data

    def lc(terms):
        return struct.pack('<I', len(terms)) + b''.join(
            struct.pack('<I', wire) + (k % P).to_bytes(32, 'little') for wire, k in terms)

    wires = 5 * n + 6
    rows = list(equations(n))
    header = struct.pack('<I32sIIIIQI', 32, P.to_bytes(32, 'little'),
                         wires, 2, 2, 0, wires, len(rows))
    return (struct.pack('<4sII', b'r1cs', 1, 3) + section(1, header)
            + section(2, b''.join(lc(terms) for row in rows for terms in row))
            + section(3, b''.join(struct.pack('<Q', i) for i in range(wires))))


def pair(n):
    if n not in WIDTHS:
        raise ValueError('unsupported division width')
    # The unsigned parameter types enforce width. All arithmetic after the
    # casts is in the field, including the constraints supplied as premises.
    args = ', '.join(f'{w}: {"pub " if w in ("x", "d") else ""}u{n}'
                     for w in ('x', 'd', 'q', 'r', 's', 'v', 't', 'h'))
    lines = [f'fn main({args}) {{']
    for q, r, s in [('q', 'r', 's'), ('v', 't', 'h')]:
        lines += [f'    assert((d as Field) * ({q} as Field) + ({r} as Field) == (x as Field));',
                  f'    assert(({r} as Field) + ({s} as Field) + 1 == (d as Field));']
    lines.extend(['    // Safety: the function records the property to verify.',
                  '    unsafe { verify_assert((q == v) & (r == t)); }', '}',
                  'unconstrained fn verify_assert(b: bool) { assert(b); }'])
    return '\n'.join(lines) + '\n'
