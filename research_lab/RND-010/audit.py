"""Независимый пересчёт RND-010: из корня опыта python3 -I -B audit.py"""
import csv
import hashlib
import json
import sys
from fractions import Fraction as F
from itertools import permutations
from math import isclose
from pathlib import Path
from statistics import median

PIN = '9384af81500d52325629ce7be37bb85a2d48bdbca8813038a8447cdd21a98be0'
MODES = ('D5', 'U4', 'G', 'S')
DIR = Path('results')


def require(ok, what):
    if not ok:
        raise ValueError(what)


def snapshot():
    manifest = Path('SNAPSHOT').read_bytes()
    require(hashlib.sha256(manifest).hexdigest() == PIN, 'SHA-256 SNAPSHOT')
    files = manifest.decode('utf-8').splitlines()
    for line in files:
        digest, name = line.split('  ', 1)
        require(hashlib.sha256(Path(name).read_bytes()).hexdigest() == digest, name)
    print('RND-010 | SHA-256 SNAPSHOT:', PIN, '| Проверено файлов:', len(files))


def rows(path, width, numeric=True):
    with Path(path).open(encoding='utf-8', newline='') as stream:
        for line, fields in enumerate(csv.reader(stream, strict=True), 1):
            require(len(fields) == width, f'{path}:{line}: число полей')
            yield tuple(map(int, fields)) if numeric else fields


def reference(role, t):
    # Коэффициенты в порядке 1, x, x², x³, x⁴; размеры G и S по роли.
    if role in ('f', 'one', 'g', 'nested'):
        return (t + ('f', 'one', 'g', 'nested').index(role), 0, 1, 0, 0), 3, 2
    if role in ('inner', 'twice'):
        return (t*t + t + int(role == 'twice'), 0, 2*t, 0, 1), 5, 3
    return {'shift': ((1, 1, 0, 0, 0), 2, 2),
            'right': ((t+1, 2, 1, 0, 0), 3, 3),
            'parallel': ((2*t+1, 2, 2, 0, 0), 3, 3)}[role]


def coefficients():
    keys, vectors, costs, unique = [], [], [], {}
    for name, fn, coord, role, param, *values in rows('records.csv', 10, False):
        key = (name, int(fn), int(coord))
        vec = tuple(map(int, values))
        expected, g, s = reference(role, int(param))
        require(vec == expected, f'Формула: {key}')
        size = (5, 4, g, s)
        require(unique.setdefault(vec, size) == size, f'Разные размеры: {key}')
        keys.append(key)
        vectors.append(vec)
        costs.append(size)
    require(keys == sorted(set(keys)) and len(keys) == 132, 'Ключи records.csv')
    require(len({k[0] for k in keys}) == 48 and len(unique) == 39, 'Состав срезов')
    seen = set()
    for i, mode, nodes, *values in rows(DIR/'coefficients.csv', 8):
        require(0 <= i < len(keys) and 0 <= mode < 4 and (i, mode) not in seen,
                f'Индекс либо дубликат: {i}, {mode}')
        require(tuple(values) == vectors[i] and nodes == costs[i][mode],
                f'Коэффициенты или узлы: {keys[i]}, {MODES[mode]}')
        seen.add((i, mode))
    require(len(seen) == len(keys)*4, 'Неполное покрытие coefficients.csv')
    print(f'48 программ; ключи {len(keys)}/132; разные векторы {len(unique)}/39; '
          f'совпало {len(seen)}/528 векторов ({5*len(seen)} коэффициентов, включая нули).')
    print('Эталон: records.csv, проверены также формулы ролей. Исходный proofs.json не проверялся.')
    sizes = {str(n): list(map(sum, zip(*part))) for n, part in
             [(132, costs), (39, unique.values())]}
    for n, counts in sizes.items():
        print(f'{n}: узлы за проход D5/U4/G/S =', '/'.join(map(str, counts)))
    return sizes


def schedule(serial):
    if serial:
        for b, order in enumerate(permutations(range(4))):
            for n in ((132, 39) if b % 2 == 0 else (39, 132)):
                for m in order:
                    yield b, n, 256, m, 1
    else:
        for b in range(20):
            for count in ((1, 256) if b % 2 == 0 else (256, 1)):
                for workers in ((1, 2) if b % 4 < 2 else (2, 1)):
                    yield b, 132, count, 3, workers


def read_times(name, sizes):
    data = list(rows(DIR/(name+'.csv'), 9))
    actual = [r[:5] for r in data]
    require(actual == list(rows(DIR/(name+'.plan'), 5)), f'{name}: порядок против .plan')
    planned = list(schedule(name == 'serial'))
    warm = sorted({(-1, *r[1:]) for r in planned})
    require(sorted(actual[:len(warm)]) == warm and actual[len(warm):] == planned,
            f'{name}: порядок или полнота')
    by_key = {}
    for pos, (b, n, count, m, w, ns, tasks, nodes, cpu) in enumerate(data):
        require(ns > 0 and tasks == n*count and nodes == sizes[str(n)][m]*count
                and cpu == (2 if name == 'dual' else 1), f'{name}:{pos+1}: счётчики')
        if b >= 0:
            by_key[b, n, count, m, w] = pos, ns
    print(f'{name}: интервалов {len(data)}, прогревов исключено {len(warm)}, '
          f'учтено {len(by_key)}. Порядок совпал с .plan, счётчики верны.')
    return by_key, dict(raw=len(data), measured=len(by_key),
                        checks_including_warmups=sum(r[6] for r in data))


def contrast(times, left, right, blocks, label):
    pairs = [(times[(b, *left)], times[(b, *right)]) for b in range(blocks)]
    ratios = [F(a, b) for (_, a), (_, b) in pairs]
    order = [ia < ib for (ia, _), (ib, _) in pairs]
    groups = [[r for r, flag in zip(ratios, order) if flag == first] for first in (True, False)]
    half = blocks // 2
    require([len(g) for g in groups] == [half, half], label + ': дисбаланс')
    halves = [ratios[:half], ratios[half:]]
    orders = list(map(median, groups))
    ms = [median(F(p[j][1], 1000000) for p in pairs) for j in (0, 1)]
    wins = sum(r > 1 for r in ratios)
    ratio = median(ratios)
    passed = ratio >= F(11, 10) and wins*5 >= blocks*4 and min(orders) > 1
    saving = median(100*(1-1/r) for r in ratios)
    def part(g):
        return f'{float(median(g)):.9f} ({sum(r > 1 for r in g)}/{len(g)})'
    print(f'{label}: {part(ratios)}; критерий: {"да" if passed else "нет"}; '
          f'мс {float(ms[0]):.7f} / {float(ms[1]):.7f}; экономия {float(saving):.5f}%')
    print('  A первым:', part(groups[0]), '| B первым:', part(groups[1]),
          '| I:', part(halves[0]), '| II:', part(halves[1]))
    return dict(n=blocks, wins=wins, ratio=ratio, orders=orders, halves=list(map(median, halves)),
                passed=passed, ms=ms, saving=saving)


def compare(calc, reported, key=''):
    if isinstance(calc, dict):
        require(calc.keys() == reported.keys(), key + ': ключи')
        for k, v in calc.items():
            compare(v, reported[k], key + '/' + k)
    elif isinstance(calc, list):
        require(len(calc) == len(reported), key + ': длина')
        for i, v in enumerate(calc):
            compare(v, reported[i], f'{key}[{i}]')
    elif isinstance(calc, F):
        require(isclose(float(calc), reported, rel_tol=0, abs_tol=1e-12),
                f'{key}: {float(calc)} != {reported}')
    else:
        require(type(calc) is type(reported) and calc == reported, key + ': расхождение')


def main():
    sys.stdout.reconfigure(encoding='utf-8', newline='\n')
    snapshot()
    sizes = coefficients()
    logs, runs, ratios = {}, {}, {}
    for name in ('serial', 'single', 'dual'):
        logs[name], runs[name] = read_times(name, sizes)
    print('serial: 24 лексикографические перестановки, порядок срезов чередуется.')
    print('single и dual: порядок длин меняется каждый блок, порядок потоков — каждые ДВА')
    print('блока (AB AB BA BA × 5 для каждой длины), не каждую пару, как можно понять PLAN.md.')
    print('Итого 10:10, но в половинах по порядку AB:BA — 6:4 и 4:6.')
    print('\nA/B — медиана отношений времён внутри блока, не отношение медиан. В скобках победы B/пары.')
    print('I, II — хронологические половины. Мс — отдельные медианы A, B за блок; экономия —')
    print('медиана 100(1−B/A), не преобразование медианы A/B. Порог до округления: корректность,')
    print('A/B ≥ 1.10, не менее 80% строгих побед B, обе медианы по порядку > 1. Половины — диагностика.')
    for n in (132, 39):
        for a, b in ((2, 3), (0, 1), (0, 3)):
            key = f'{n}_{MODES[a]}-{MODES[b]}'
            ratios[key] = contrast(logs['serial'], (n, 256, a, 1), (n, 256, b, 1), 24,
                                   f'{n} × 256 {MODES[a]}/{MODES[b]}')
    for name in ('single', 'dual'):
        for count in (1, 256):
            ratios[f'{name}_{count}'] = contrast(logs[name], (132, count, 3, 1),
                    (132, count, 3, 2), 20, f'{name} 132 × {count} S 1 поток/2 потока')
    report = json.loads((DIR/'summary.json').read_text(encoding='utf-8'))
    for k, obj in [('ratios', ratios), ('runs', runs), ('sizes', sizes)]:
        compare(obj, report[k], k)
    print('\nСверка после пересчёта: summary.json, ratios/runs/sizes — совпадение (допуск 1e−12).')
    print('Раздел small вне аудита. Код опыта и бенчмарк не запускались.')
    print('\nИнтерпретация')
    print('Первичное сравнение — G/S на 132 координатах. Время S меньше во всех блоках;')
    print('вывод не меняется при разделении по порядку или половинам. На 39 уникальных')
    print('полиномах эффект близок, но это подмножество тех же данных, не независимая репликация.')
    print('D5 использует общую границу степени, G — индивидуальную; преимущество S перед')
    print('D5 нельзя целиком приписать знанию пропущенных степеней. U4 тоже опирается')
    print('на общее ограничение: нет кубического члена. Вывод не относится ко всем полиномам.')
    print('Два потока прошли критерий только при маске 2 CPU и 256 проходах. При одном')
    print('проходе они проиграли все пары при обеих масках. Старт и ожидание включены;')
    print('отдельный вклад этих затрат не измерен. Это результат для пакета, не одной интерполяции.')
    print('Сбалансированный порядок не исключает дрейф: перестановки не случайны.')
    seq = logs['serial']
    counts = [sum(seq[b, 132, 256, 2, 1][0] < seq[b, 132, 256, 3, 1][0]
                  for b in range(start, start+6)) for start in range(0, 24, 6)]
    print('Число блоков с G перед S по последовательным шестёркам:', ', '.join(map(str, counts))+'.')
    print('Парные пороги описывают одну серию, не статистическую значимость. Повторы внутри')
    print('блока не независимы. Из журналов нельзя подтвердить фактическую загрузку CPU.')
    print('Время включает вычисление значений, интерполяцию и проверку, но не подготовку')
    print('матриц. Нельзя вывести ускорение scan, рост разрешимости или эффект на других CPU.')


if __name__ == '__main__':
    main()
