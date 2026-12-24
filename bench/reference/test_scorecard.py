"""Synthetic arithmetic and completeness checks. These are not ABED measurements."""
import unittest,tempfile,csv
from pathlib import Path
from day06_scorecard import fields,frames,report,load
class Check(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.f=Path(self.t.name)/'synthetic.csv'
        self.rows=[[r[3],r[2],'ok','1','100' if r[2]=='whole' else '110',str(262144 if r[2]=='whole' else 0),
                    '1' if r[2]=='whole' else '0','2','0.5'] for r in frames()]
    def run_rows(self):
        with self.f.open('w',newline='') as f:
            w=csv.writer(f)
            w.writerow(fields)
            w.writerows(self.rows)
        return load(self.f)
    def test_math(self):
        result=report(self.run_rows())['burst']
        self.assertEqual(result['whole']['n'],3600)
        self.assertAlmostEqual(result['origin_bytes_reduction_seed_charged'],1-2/120)
        self.assertAlmostEqual(result['p95_ratio']['upper95'],1.10)
    def test_missing(self):
        self.rows.pop()
        with self.assertRaises(ValueError):self.run_rows()
    def test_duplicate(self):
        self.rows.append(self.rows[-1])
        with self.assertRaises(ValueError):self.run_rows()
    def test_unverified(self):
        self.rows[-1][3]='0'
        with self.assertRaises(ValueError):self.run_rows()
    def test_no_success(self):
        for row in self.rows:
            if row[1]=='frozen':row[2:5]=['timeout','0','']
        result=report(self.run_rows())['burst']
        self.assertEqual(result['p95_ratio'],'inconclusive')
        self.assertEqual(result['sensitivity_ratio']['median'],150)
if __name__=='__main__':unittest.main()

