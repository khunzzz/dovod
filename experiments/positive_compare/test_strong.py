"""Strong proof versions when all targets survive a dropped constraint."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from strong import replay


class StrongVersions(unittest.TestCase):
    def test_omission_alone_requires_v3_even_without_pivot(self):
        goal = dict(program=0, circuit=0, outputs=1, intermediates=31,
                    schema='dovod-strong-bn254-v1', fixed='all-params', artifact_sha256='0'*64)
        statement = dict(goal, schema='dovod-strong-bn254-v3')
        proof = dict(statement=statement, steps=[[i] for i in range(1, 33)])
        receipt = dict(statement=statement, status='verified', targets=32,
                       classification='strong_determinism', omitted_black_boxes=[0])
        raw = json.dumps(proof).encode()
        with patch('strong.subprocess.check_output', return_value=json.dumps(receipt)):
            replay('dovod', Path('case.json'), raw, goal)
        receipt['omitted_black_boxes'] = []
        with patch('strong.subprocess.check_output', return_value=json.dumps(receipt)):
            with self.assertRaises(ValueError):
                replay('dovod', Path('case.json'), raw, goal)
