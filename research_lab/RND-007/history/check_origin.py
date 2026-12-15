#!/usr/bin/env python3
"""Сверка локальных Git-объектов, без checkout и без чтения рабочей копии."""
from pathlib import Path
import os
import subprocess as sp

ROOT = Path(__file__).resolve().parents[3]
ENV = dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_NO_LAZY_FETCH='1',
           GIT_ALLOW_PROTOCOL='', GIT_NO_REPLACE_OBJECTS='1')
BASE = '89f04d72cfa797fa25bc0e5a8565bbac09edf0a4'
REVISIONS = (BASE,
             '8bb54169d36a724bf607e87fa310628f0c3cc9fb',
             'e017615179bf570bb397af81c326ce675a0ceebb')
BLOBS = {
    'docs/research/README.md': '182ab48d79b6f362af1854c955041f6b51b58981',
    'docs/research/ОТЧЁТ.md': 'f9e528275967bb70f449cc45f4a3f7288be33b24',
    'research_lab/RND-001/05_PREVIOUS_REPORTS_REVIEW.md': '26a5fb6832aaa6b43346b1f5e0d33d8833980739',
    'research_lab/RND-001/10_ROADMAP.md': 'bc19e9aaaae7d4568cdc7bde2152d40a5fe325f8',
    'research_lab/RND-001/FINAL_REPORT.md': '6b31d841335eb2860ae788d8914fd8b29d2286a1',
    'research_lab/RND-001/MISSION.md': '8c07c4919aba0e1a312e77c8e6c6be16aab4115c',
    'research_lab/RND-006/01_SCOPE.md': '4d8cbe5d9fe3fe1eb4b7df7c103d28a3955cbd9e',
}


def git(*args):
    return sp.check_output(['git', *args], cwd=ROOT, env=ENV, text=True).strip()


try:
    for rev in REVISIONS:
        if git('cat-file', '-t', rev) != 'commit':
            raise SystemExit('Не коммит: ' + rev)
        print(git('show', '-s', '--format=%H %cI', rev))
    for path, expected in BLOBS.items():
        actual = git('rev-parse', '--verify', BASE + ':' + path)
        if actual != expected or git('cat-file', '-t', actual) != 'blob':
            raise SystemExit('Не совпадает Git-объект: ' + path)
        print(actual, path)
    import csv, hashlib, json
    from collections import Counter
    obj = json.loads(Path(__file__).with_name('corpus_counts.json').read_bytes())
    if obj['revision'] != BASE or obj['root'] != 'experiments/datasets/corpus/':raise ValueError('wrong archive')
    for name, saved in obj['files'].items():
        raw = sp.check_output(['git', 'show', BASE+':'+obj['root']+name],cwd=ROOT,env=ENV)
        calc: dict[str,object] = dict(sha256=hashlib.sha256(raw).hexdigest())
        if name.endswith('.tsv'):
            data = list(csv.DictReader(raw.decode().splitlines(),delimiter='\t'))
            prefix = 'scan_' if name == 'compiler_regression_manifest.tsv' else ''
            calc.update(rows=len(data), cases=len(set(row['case'] for row in data)), modes=Counter(row[prefix+'fixed']+'/'+row[prefix+'targets'] for row in data))
        if calc != saved: raise ValueError(name)
    hist = json.loads(Path(__file__).with_name('sample.json').read_bytes())
    raw = sp.check_output(['git','show',BASE+':research_lab/RND-001/evidence/results.json'],cwd=ROOT,env=ENV)
    sample = json.loads(raw)
    if hashlib.sha256(raw).hexdigest()!=hist['sha256'] or hist['fixed']!=sample['fixed_mode']:raise ValueError('historical origin')
    for source, subset in zip(sample['realistic_sample'],hist['rows'],strict=True):
        if subset!={k:source[k] for k in subset}:raise ValueError('projection')
    print('OK: документов', len(BLOBS), '· локальных тегов', len(git('tag', '--list').splitlines()), '· корпус',len(obj['files']),'· образцов',len(hist['rows']))
except (OSError, sp.CalledProcessError) as exc:
    raise SystemExit('Нет доступа к локальному Git-объекту: ' + str(exc))
