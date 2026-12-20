"""Paired positive proof replay on compiled integer division and control flow."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile

from local import compile_case
from packing import compare

UPSTREAM = """
a_2_div arithmetic_binary_operations bit_shifts_comptime
bit_shifts_runtime bit_shifts_u128 division_by_max
inactive_signed_bitshift regression_field_div_truncate shift_left_rhs_value_casted_from_smaller_type
shift_right_overflow shl_signed_regression_9661 signed_arithmetic
signed_bitshift signed_cmp signed_comparison
signed_div signed_division signed_inactive_division_by_zero
signed_integer_or_max signed_overflow_in_else_regression_8617 signed_truncation
u128_type u16_support unsigned_to_signed_cast
""".split()
TYPES = ('u8', 'u16', 'u32', 'u64', 'u128', 'i8', 'i16', 'i32', 'i64')
FORMS = {
    'div': 'x/y', 'rem': 'x%y', 'both': '(x/y,x%y)', 'chain': '(x/y) / z',
    'branch': 'if b {x/y} else {z}', 'select': 'if b {x/y} else {x/z}',
    'nested': 'if b {if c {x/y} else {z}} else {x/z}',
}


def programs():
    for name in UPSTREAM:
        yield 'noir', name, None
    for t in TYPES:
        for label, expr in FORMS.items():
            params = 'b:bool,c:bool,' if label == 'nested' else ('b:bool,' if 'if ' in expr else '')
            params += f'x:{t},y:{t}' + (f',z:{t}' if 'z' in expr else '')
            out = t if label != 'both' else f'({t},{t})'
            yield 'generated', f'{label}_{t}', f'fn main({params}) -> pub {out} {{ {expr} }}'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('dovod', 'base', 'nargo', 'noir'):
        parser.add_argument('--' + name, type=lambda s: Path(s).resolve(strict=True),
                            required=name != 'base')
    parser.add_argument('--jobs', type=int, default=1)
    args = parser.parse_args()
    totals = defaultdict(Counter)
    with tempfile.TemporaryDirectory() as tmp:
        def run(case):
            group, name, src = case
            artifact = compile_case(args, Path(tmp) / name, src)
            result = compare(args, artifact, group, None)
            if group == 'generated':
                outputs = 2 if name.startswith('both_') else 1
                if result['outputs'] != outputs or result['static_outputs'] != outputs or not result['weak']:
                    raise ValueError(f'missing output proof for {name}')
            return group, name, result

        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for group, name, result in pool.map(run, programs()):
                totals[group].update(result)
                print(name, dict(result), flush=True)
    for group, result in totals.items():
        print('TOTAL', group, dict(result))


if __name__ == '__main__':
    main()
