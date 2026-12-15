import json
import unittest

import study


class Product(unittest.TestCase):
    def test_every_size(self):
        import product
        packet = json.loads((study.D / 'runs/templates.json').read_bytes())
        series = product.count(packet)
        expected = json.loads((study.D / 'summary.json').read_bytes())['cover']
        self.assertEqual(series, expected['distribution'])
        self.assertEqual(series[5], 12 * 10 * 22 * 4 * 16)

    def test_changed_support(self):
        import product
        packet = json.loads((study.D / 'runs/templates.json').read_bytes())
        packet['programs'][0]['refs'].clear()
        with self.assertRaisesRegex(ValueError, 'profile'):
            product.count(packet)
