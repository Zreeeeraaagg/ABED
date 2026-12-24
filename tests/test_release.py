import unittest
from bench.run import loads
from bench.reference.schedule import frames
from bench.experiment import PLAN
from bench.report import nearest


class Schedule(unittest.TestCase):
    def test_pdf_schedule(self):
        expected = list(frames())
        observed = list(loads(PLAN))
        self.assertEqual(len(expected), 9300)
        self.assertEqual(len(observed), len(expected))
        fields = "block arm_order policy pair_id offset_ms resource browser_lane primary".split()
        self.assertEqual(
            [tuple(row[k] for k in fields) for row in observed],
            [tuple(map(str, x)) for x in expected],
        )
        self.assertEqual(len({row["request_id"] for row in observed}), 9300)

    def test_nearest_rank(self):
        self.assertEqual(nearest(list(range(1, 121))), 114)
        self.assertIsNone(nearest([]))
