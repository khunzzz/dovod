"""One positive Boolean selection identity, expressed for three different front ends."""
import argparse
import json
from pathlib import Path
import struct
import tempfile

import compare
import diagrams
from equivalent import programs

WIDTHS = (8, 16, 32, 64, 128)


def encoded(n, zero=False):
    if n not in WIDTHS:
        raise ValueError(n)
    # 1 is the output. Shared inputs x, y, then n bits. The two
    # candidates are computed unconditionally. A final internal bit
    # selects either one, so output uniqueness is equivalent to equality.
    def unit(w):
        return [(w, 1)]

    def diff(a, b):
        return [(a, 1), (b, -1)]

    rows = [(unit(i), unit(i), unit(i)) for i in range(4, n+4)]
    bits = [diff(0, i) if zero else unit(i) for i in range(4, n+4)]
    def product(factors):
        m = factors[0]
        for b in factors[1:]:
            out = 4 + len(rows)
            rows.append((m, b, unit(out)))
            m = unit(out)
        return m

    forward = product(bits)
    backward = product(bits[::-1]) if zero else forward
    t, left, xx, yy, right, selector = range(len(rows)+4, len(rows)+10)
    rows += [(forward, diff(2, 3), diff(t, 3)),
             (unit(t), unit(t), unit(left)),
             (unit(2), unit(2), unit(xx)),
             (unit(3), unit(3), unit(yy)),
             (backward, diff(xx, yy), diff(right, yy)),
             (unit(selector), unit(selector), unit(selector)),
             (unit(selector), diff(right, left), diff(1, left))]

    def section(tag, data):
        return struct.pack('<IQ', tag, len(data)) + data

    def lc(terms):
        return struct.pack('<I', len(terms)) + b''.join(
            struct.pack('<I', i) + (k % compare.P).to_bytes(32, 'little') for i, k in terms)

    wires = selector+1
    header = struct.pack('<I32sIIIIQI', 32, compare.P.to_bytes(32, 'little'), wires,
                         1, n+2, 0, wires, len(rows))
    return (struct.pack('<4sII', b'r1cs', 1, 3) + section(1, header)
            + section(2, b''.join(lc(terms) for row in rows for terms in row))
            + section(3, b''.join(struct.pack('<Q', i) for i in range(wires))))


def nave(n, zero=False):
    if zero:
        return f'''fn main(bits: pub [Field; {n}], x: pub Field, y: pub Field) {{
    let mut m: Field = 1;
    let mut p: Field = 1;
    for i in 0..{n} {{
        assert(bits[i] * bits[i] == bits[i]);
        m = m * (1 - bits[i]);
        p = p * (1 - bits[{n-1}-i]);
    }}
    let t = y + m * (x-y);
    let r = y*y + p * (x*x - y*y);
    // Safety: the function records the assertion to verify.
    unsafe {{ verify_assert(t*t == r); }}
}}
unconstrained fn verify_assert(b: bool) {{ assert(b); }}
'''
    return f'''fn main(bits: pub [Field; {n}], x: pub Field, y: pub Field) {{
    let mut m: Field = 1;
    for i in 0..{n} {{
        assert(bits[i] * bits[i] == bits[i]);
        m = m * bits[i];
    }}
    let t = y + m * (x-y);
    let r = y*y + m * (x*x - y*y);
    // Safety: the function records the assertion to verify.
    unsafe {{ verify_assert(t*t == r); }}
}}
unconstrained fn verify_assert(b: bool) {{ assert(b); }}
'''


def run(args, folder, n):
    folder.mkdir()
    (folder/'bin').mkdir()
    (folder/'bin/cvc5').symlink_to(args.cvc5)
    if args.zero_mask:
        left, right = diagrams.zero_mask(n)
    else:
        _, left, right = next(p for p in programs() if p[0] == f'mask_{n}')
    for name, src in [('left', left), ('right', right), ('nave', nave(n, args.zero_mask))]:
        project = folder/name
        (project/'src').mkdir(parents=True)
        (project/'src/main.nr').write_text(src + '\n')
        (project/'Nargo.toml').write_text('[package]\nname="sample"\ntype="bin"\nauthors=[]\n')
        if name != 'nave':
            setup = compare.invoke(args.nargo, ['compile'], project, 45)
            if setup['status'] != 'completed':
                raise ValueError(setup['stderr'][:350])
    (folder/'mask.r1cs').write_bytes(encoded(n, args.zero_mask))
    a, b = [f'{name}/target/sample.json' for name in ['left', 'right']]
    picus = ['check', '--r1cs', 'mask.r1cs', '--format', 'json']
    if args.picus_timeout_ms is not None:
        picus.extend(['--timeout', str(args.picus_timeout_ms)])
    for tool, cmd, path in [('dovod', ['proof', 'equivalent', a, b], folder),
                            ('picus', picus, folder),
                            ('nave', ['formal-verify', '--backend=ff-gb', '--verbose=quiet'], folder/'nave')]:
        result = compare.invoke(getattr(args, tool), cmd, path, args.budget, str(folder/'bin'))
        state = result['status']
        if tool == 'dovod' and state == 'completed':
            (folder/'proof.json').write_text(result['stdout'])
            result = compare.invoke(args.dovod, [*cmd, '--verify', 'proof.json'], folder, args.budget)
            state = result['status']
        if state == 'completed':
            if tool == 'dovod':
                r = json.loads(result['stdout'])
                s = r['statement']
                ok = (r['status'] == 'verified' and r['property'] == 'total_output_equivalence_on_domain'
                      and s['left']['artifact_sha256'] == compare.sha(folder/a)
                      and s['right']['artifact_sha256'] == compare.sha(folder/b)
                      and s['inputs'] == [[i, i] for i in range(n+2)]
                      and s['ranges'] == [[i, 1] for i in range(n)]
                      and s['outputs'] == [[n+2, n+2]])
            elif tool == 'picus':
                doc = json.loads(result['stdout'])
                meta = doc['circuit']
                extra = n-1 if args.zero_mask else 0
                ok = (doc['result'] == 'safe' and 'counter_example' not in doc and
                      [meta[k] for k in ('wires', 'constraints', 'pub_out', 'pub_in', 'prv_in')]
                      == [2*n+9+extra, 2*n+6+extra, 1, n+2, 0])
            else:
                ok = compare.accept(tool, result['stdout'].encode(), result['stderr'].encode(), None)
            state = 'verified' if ok else 'unconfirmed'
        print(n, tool, state, flush=True)
        if state not in ('verified', 'timeout'):
            print(result.get('stderr', '')[:300], result.get('stdout', '')[:300], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in compare.DEFAULT:
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    parser.add_argument('--budget', type=int, default=10)
    parser.add_argument('--picus-timeout-ms', type=int, help='optional Picus per-query timeout')
    parser.add_argument('--width', type=int, choices=WIDTHS)
    parser.add_argument('--zero-mask', action='store_true',
                        help='multiply complemented bits in opposite orders')
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for n in ([args.width] if args.width else WIDTHS):
            run(args, Path(tmp)/str(n), n)


if __name__ == '__main__':
    main()
