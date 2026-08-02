"""Unit tests for gscgap core logic. Run with: python3 -m unittest"""

import unittest

from gscgap.gaps import (MIN_IMPRESSIONS, MIN_POSITION, MAX_POSITION,
                         find_gaps, group_variants, top_gaps, normalize_query)


def row(query, impressions, clicks=0, position=10.0):
    return {
        "query": query, "impressions": impressions, "clicks": clicks,
        "position": position,
    }


class FindGapsTest(unittest.TestCase):
    def test_includes_actionable_query(self):
        gaps = find_gaps([row("best massage hcmc", 500, 0, 11.2)])
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["query"], "best massage hcmc")
        self.assertEqual(gaps[0]["impressions"], 500)
        self.assertEqual(gaps[0]["ctr"], 0.0)

    def test_reads_real_api_shape_keys(self):
        # The live GSC API returns queries under `keys`, not `query`.
        api_rows = [{
            "keys": ["shiatsu quan 7"], "clicks": 0, "impressions": 5452,
            "position": 5.3, "ctr": 0.0,
        }]
        gaps = find_gaps(api_rows)
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["query"], "shiatsu quan 7")
        self.assertEqual(gaps[0]["impressions"], 5452)

    def test_excludes_queries_with_clicks(self):
        gaps = find_gaps([row("already ranking", 900, 45, 3.1)])
        self.assertEqual(gaps, [])

    def test_excludes_below_min_impressions(self):
        gaps = find_gaps([row("tiny query", 10, 0, 9.0)])
        self.assertEqual(gaps, [])

    def test_excludes_best_positions(self):
        # Position 1-4 means you're already winning — not a gap.
        gaps = find_gaps([row("winning query", 800, 0, 3.0)])
        self.assertEqual(gaps, [])

    def test_excludes_beyond_max_position(self):
        gaps = find_gaps([row("page 3 query", 600, 0, 21.0)])
        self.assertEqual(gaps, [])

    def test_ranking_prefers_high_impressions_close_to_page_1(self):
        a = row("close to page 1", 1000, 0, 6.0)
        b = row("deeper", 1500, 0, 14.0)
        gaps = find_gaps([a, b])
        self.assertEqual(gaps[0]["query"], "close to page 1")

    def test_custom_band(self):
        gaps = find_gaps([row("deep query", 300, 0, 22.0)],
                         min_position=5.0, max_position=30.0)
        self.assertEqual(len(gaps), 1)

    def test_custom_min_impressions(self):
        gaps = find_gaps([row("small query", 10, 0, 9.0)],
                         min_impressions=5)
        self.assertEqual(len(gaps), 1)


class GroupVariantsTest(unittest.TestCase):
    def test_groups_similar_queries(self):
        gaps = find_gaps([
            row("react to nextjs migration", 600, 0, 10.0),
            row("react to next js", 500, 0, 11.0),
        ])
        grouped = group_variants(gaps)
        self.assertEqual(len(grouped), 1)
        self.assertEqual(grouped[0]["impressions"], 1100)
        self.assertEqual(grouped[0]["variants"], 2)

    def test_keeps_distinct_topics_separate(self):
        gaps = find_gaps([
            row("massage near me", 600, 0, 10.0),
            row("deep tissue benefits", 400, 0, 9.0),
        ])
        grouped = group_variants(gaps)
        self.assertEqual(len(grouped), 2)


class TopGapsTest(unittest.TestCase):
    def test_limit(self):
        gaps = [{"query": "q%d" % i, "score": i} for i in range(20)]
        self.assertEqual(len(top_gaps(gaps, 5)), 5)


class NormalizeTest(unittest.TestCase):
    def test_normalizes_punctuation(self):
        self.assertEqual(normalize_query("React-to-Next.js!"),
                         "react to next js")


if __name__ == "__main__":
    unittest.main()
