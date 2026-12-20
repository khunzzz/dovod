"""One positive property across ACIR, R1CS and an explicit pair of Noir executions."""
import argparse
from collections import Counter
import json
from pathlib import Path
import struct
import tempfile

import compare
import division

WIDTHS = (2, 8, 32, 64, 128, 253)


def encoded(n):
    if not 1 <= n <= 253:
        raise ValueError('the range alone must exclude a second representative')

    def section(tag, data):
        return struct.pack('<IQ', tag, len(data)) + data

    def lc(terms):
        return struct.pack('<I', len(terms)) + b''.join(
            struct.pack('<I', wire) + k.to_bytes(32, 'little') for wire, k in terms)

    # 1, all public output bits from low to high, one shared field input x.
    header = struct.pack('<I32sIIIIQI', 32, compare.P.to_bytes(32, 'little'),
                         n+2, n, 1, 0, n+2, n+1)
    rows = bytearray()
    for i in range(1, n+1):
        bit = lc([(i, 1)])
        rows += bit * 3  # bit * bit = bit
    rows += lc([(i+1, 1 << i) for i in range(n)]) + lc([(0, 1)]) + lc([(n+1, 1)])
    labels = b''.join(struct.pack('<Q', w) for w in range(n+2))
    return (struct.pack('<4sII', b'r1cs', 1, 3) + section(1, header)
            + section(2, rows) + section(3, labels))


def balanced(parts):
    if len(parts) == 1:
        return parts[0]
    middle = len(parts) // 2
    return f'({balanced(parts[:middle])} + {balanced(parts[middle:])})'


def pair(n):
    lines = [f'fn main(x: pub Field, a: [Field; {n}], b: [Field; {n}]) {{']
    for name in ('a', 'b'):
        for i in range(n):
            lines.append(f'    assert({name}[{i}] * {name}[{i}] == {name}[{i}]);')
        parts = balanced([f'{1 << i} * {name}[{i}]' for i in range(n)])
        lines.append(f'    assert({parts} == x);')
    lines.extend(['    // Safety: the function records the property to verify.',
                  '    unsafe { verify_assert(a == b); }', '}',
                  'unconstrained fn verify_assert(b: bool) { assert(b); }'])
    return '\n'.join(lines) + '\n'


def run(args, folder, n):
    folder.mkdir()
    if args.division:
        source = f'fn main(x: pub u{n}, d: pub u{n}) -> pub (u{n}, u{n}) {{ (x/d, x%d) }}'
        claim, data = division.pair(n), division.encoded(n)
        outputs, shape = 2, [5*n+6, 5*n+7, 2, 2, 0]
    else:
        source = f'fn main(x: pub Field) -> pub [bool; {n}] {{ x.to_le_bits() }}'
        claim, data = pair(n), encoded(n)
        outputs, shape = n, [n+2, n+1, n, 1, 0]
    for name, src in [('dovod', source), ('nave', claim)]:
        project = folder/name
        (project/'src').mkdir(parents=True)
        (project/'src/main.nr').write_text(src + '\n')
        (project/'Nargo.toml').write_text('[package]\nname="sample"\ntype="bin"\nauthors=[]\n')
    (folder/'bits.r1cs').write_bytes(data)
    (folder/'bin').mkdir()
    (folder/'bin/cvc5').symlink_to(args.cvc5)
    setup = compare.invoke(args.nargo, ['compile'], folder/'dovod', 45)
    if setup['status'] != 'completed':
        raise ValueError(setup['stderr'][:500])
    artifact = 'target/sample.json'
    for tool, cmd, path in [('dovod', ['proof', 'strong', artifact], folder/'dovod'),
                            ('picus', ['check', '--r1cs', 'bits.r1cs', '--format', 'json'], folder),
                            ('nave', ['formal-verify', '--backend=ff-gb', '--verbose=quiet'], folder/'nave')]:
        result = compare.invoke(getattr(args, tool), cmd, path, args.budget, str(folder/'bin'))
        state = result['status']
        if state == 'completed':
            if tool == 'dovod':
                (path/'proof.json').write_text(result['stdout'])
                checked = compare.invoke(args.dovod, ['proof', 'strong', artifact, '--verify', 'proof.json'],
                                         path, args.budget)
                receipt = json.loads(checked['stdout'])
                goal = receipt['statement']
                ok = (checked['status'] == 'completed' and receipt['status'] == 'verified'
                      and receipt['classification'] == 'strong_determinism'
                      and goal['artifact_sha256'] == compare.sha(path/artifact)
                      and goal['fixed'] == 'all-params' and goal['outputs'] == outputs
                      and goal['program'] == goal['circuit'] == 0)
            elif tool == 'picus':
                doc = json.loads(result['stdout'])
                meta = doc['circuit']
                ok = (doc['result'] == 'safe' and 'counter_example' not in doc and
                      [meta[k] for k in ('wires', 'constraints', 'pub_out', 'pub_in', 'prv_in')]
                      == shape)
            else:
                ok = compare.accept(tool, result['stdout'].encode(), result['stderr'].encode(), None)
            state = 'verified' if ok else 'unconfirmed'
        print(n, tool, state, flush=True)
        if state not in ('verified', 'timeout'):
            print(result.get('stderr', '')[:300], result.get('stdout', '')[:300], flush=True)
        yield tool, state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in compare.DEFAULT:
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True), required=True)
    parser.add_argument('--budget', type=int, default=5)
    parser.add_argument('--width', type=int, choices=WIDTHS)
    parser.add_argument('--division', action='store_true', help='unsigned quotient and remainder')
    args = parser.parse_args()
    widths = division.WIDTHS if args.division else WIDTHS
    if args.width and args.width not in widths:
        parser.error('unsupported width for this property')
    with tempfile.TemporaryDirectory() as tmp:
        counts = Counter()
        for width in ([args.width] if args.width else widths):
            counts.update(run(args, Path(tmp)/str(width), width))
        print(counts)


if __name__ == '__main__':
    main()
