import csv
import io
import unittest

from pairs import summarize


class PairTests(unittest.TestCase):
    def test_counts_are_per_package_and_per_artifact(self):
        data = io.StringIO()
        writer = csv.writer(data)
        writer.writerow('repo revision package_sha256 selected first second rc1 rc2 acir1 acir2 abi1 abi2 exact_repeat'.split())
        pair = ['a', '1' * 40, '2' * 64, 1, 'built', 'built', 0, 0, 'a' * 64, 'a' * 64, 'b' * 64, 'b' * 64, 1]
        writer.writerow(pair)
        writer.writerow(['b', *pair[1:]])
        writer.writerow(['tutorial', *pair[1:]])
        writer.writerow(['b', pair[1], '3' * 64, 1, 'nonzero', 'nonzero', 1, 1, '', '', '', '', ''])
        writer.writerow(['a', pair[1], '4' * 64, 0, 'excluded', 'excluded', '', '', '', '', '', '', ''])
        def read():
            return summarize(io.StringIO(data.getvalue()), {'a', 'b'})

        self.assertEqual(read(), {'selected': 3, 'repeated': 2, 'unique_acir': 1, 'failed': 1, 'different': 0})
        with self.assertRaisesRegex(ValueError, 'no selected'):
            summarize(io.StringIO(data.getvalue()), {'a', 'absent'})
        other = data.getvalue().replace('b' * 64 + ',1\r\n', 'c' * 64 + ',1\r\n')
        with self.assertRaisesRegex(ValueError, 'contradicts'):
            summarize(io.StringIO(other), {'a', 'b'})
        changed = other.replace('c' * 64 + ',1', 'c' * 64 + ',0')
        mismatch = summarize(io.StringIO(changed), {'a', 'b'})
        self.assertEqual((mismatch['different'], mismatch['unique_acir']), (2, 0))
        writer.writerow(pair)
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            read()


if __name__ == '__main__':
    unittest.main()
