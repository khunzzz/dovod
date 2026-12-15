"""A report can reproduce its own typographical error. Compare cells by semantics."""
from pathlib import Path
import unittest,json
import verify

class Layout(unittest.TestCase):
    def test_headings(self):
        name='Контроль'; row=dict(complete=7,warned=1,n=8,bytecode=6,ops=5,matched=4,off=3,proof=2,silent_both=0)
        for stats in [row,dict(reversed(row.items()))]:
            s=verify.report([],dict(slices={name:stats},methods=[],shared=[]),{}).decode().splitlines()
            self.assertEqual([c.strip() for c in s[6].strip('|').split('|')],[name,'8','7','1','6','5','4','3','2','0'])
    def test_file(self):
        d=Path(__file__).parent/'series'
        s=(d/'REPORT.md').read_text().splitlines()
        cells=lambda l:[v.strip() for v in l.strip('|').split('|')]
        names=cells(s[4]); groups=json.loads((d/'summary.json').read_bytes())['slices']
        self.assertEqual(len(groups),6)
        for l in s[6:12]:
            row=dict(zip(names,cells(l),strict=True));data=groups[row['Срез']]
            self.assertEqual(int(row['С предупреждением']),data['warned'])
            self.assertEqual(int(row['Обе команды успешны']),data['complete'])
if __name__=='__main__':unittest.main()
