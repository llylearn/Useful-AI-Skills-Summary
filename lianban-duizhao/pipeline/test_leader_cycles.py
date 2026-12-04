# -*- coding: utf-8 -*-
import unittest

from leader_cycles import (FIRST_FIRST, SECOND_CATCH_UP, SECOND_SAME_BREAK,
                           SELF_FIRST_LEADER_SECOND, SELF_SECOND_LEADER_FIRST,
                           derive_leader_maps)

DAYS = [
    "2024-01-01", "2024-01-02", "2024-01-03", "2024-01-04", "2024-01-05",
    "2024-01-08", "2024-01-09", "2024-01-10", "2024-01-11", "2024-01-12",
    "2024-01-15", "2024-01-16", "2024-01-17", "2024-01-18", "2024-01-19",
    "2024-01-22", "2024-01-23", "2024-01-24", "2024-01-25", "2024-01-26",
    "2024-01-29", "2024-01-30", "2024-01-31", "2024-02-01", "2024-02-02",
    "2024-02-05", "2024-02-06", "2024-02-07", "2024-02-08", "2024-02-09",
]


def market():
    return {d: [] for d in DAYS}


def put(daily, index, code, lb):
    daily[DAYS[index]].append({"code": code, "name": code, "lb": lb})


def add_cycle(daily, code, start, height):
    for offset in range(height):
        put(daily, start + offset, code, offset + 1)


class LeaderCycleTests(unittest.TestCase):
    def test_break_date_and_active_exclusion(self):
        daily = market()
        add_cycle(daily, "A", 0, 5)
        add_cycle(daily, "C", len(DAYS) - 5, 5)
        result = derive_leader_maps(daily, {"A", "C"})
        period = result["old_dragons"]["A"][0]
        self.assertEqual(period["start_date"], DAYS[0])
        self.assertEqual(period["second_board_date"], DAYS[1])
        self.assertEqual(period["last_board_date"], DAYS[4])
        self.assertEqual(period["break_date"], DAYS[5])
        self.assertEqual(period["max_lb"], 5)
        self.assertNotIn("C", result["old_dragons"], "当前未断板不能提前称老龙")

    def test_missing_observed_first_board_is_not_invented(self):
        daily = market()
        put(daily, 0, "A", 3)
        result = derive_leader_maps(daily, {"A"})
        self.assertNotIn("A", result["old_dragons"])

    def test_tied_highest_counts_as_leading(self):
        daily = market()
        add_cycle(daily, "A", 0, 5)
        add_cycle(daily, "B", 0, 5)
        result = derive_leader_maps(daily, {"A", "B"})
        self.assertIn("A", result["old_dragons"])
        self.assertIn("B", result["old_dragons"])

    def test_leader_requires_at_least_five_boards(self):
        daily = market()
        add_cycle(daily, "A", 0, 4)
        add_cycle(daily, "B", 0, 4)
        add_cycle(daily, "X", 0, 1)
        result = derive_leader_maps(daily, {"A", "B", "X"})
        self.assertNotIn("A", result["old_dragons"])
        self.assertNotIn("B", result["old_dragons"])
        self.assertNotIn("X", result["guides"])

    def test_same_day_two_distinct_leaders_is_guide(self):
        daily = market()
        add_cycle(daily, "A", 0, 5)
        add_cycle(daily, "B", 0, 5)
        add_cycle(daily, "X", 0, 1)
        result = derive_leader_maps(daily, {"A", "B", "X"})
        rows = result["guides"]["X"]
        self.assertEqual({p["code"] for p in rows}, {"A", "B"})
        self.assertTrue(all(p["relation"] == FIRST_FIRST for p in rows))

    def test_cross_date_first_first_does_not_accumulate(self):
        daily = market()
        add_cycle(daily, "A", 0, 5)
        add_cycle(daily, "B", 10, 5)
        add_cycle(daily, "X", 0, 1)
        add_cycle(daily, "X", 10, 1)
        result = derive_leader_maps(daily, {"A", "B", "X"})
        self.assertNotIn("X", result["guides"], "首板×首板仍要求同一天至少两个龙头")

    def test_self_second_matches_two_leader_firsts(self):
        daily = market()
        add_cycle(daily, "X", 0, 2)
        add_cycle(daily, "A", 1, 5)
        add_cycle(daily, "X", 10, 2)
        add_cycle(daily, "B", 11, 5)
        result = derive_leader_maps(daily, {"A", "B", "X"})
        rows = result["guides"]["X"]
        self.assertEqual({p["code"] for p in rows}, {"A", "B"})
        self.assertTrue(all(p["relation"] == SELF_SECOND_LEADER_FIRST for p in rows))
        self.assertEqual({p["stock_date"] for p in rows}, {DAYS[1], DAYS[11]})

    def test_self_first_matches_two_leader_seconds(self):
        daily = market()
        add_cycle(daily, "A", 0, 5)
        add_cycle(daily, "X", 1, 1)
        add_cycle(daily, "B", 10, 5)
        add_cycle(daily, "X", 11, 1)
        result = derive_leader_maps(daily, {"A", "B", "X"})
        rows = result["guides"]["X"]
        self.assertEqual({p["code"] for p in rows}, {"A", "B"})
        self.assertTrue(all(p["relation"] == SELF_FIRST_LEADER_SECOND for p in rows))
        self.assertEqual({p["stock_date"] for p in rows}, {DAYS[1], DAYS[11]})

    def test_rivals_share_first_board_and_both_reach_second(self):
        daily = market()
        add_cycle(daily, "A", 0, 3)
        add_cycle(daily, "B", 0, 2)
        add_cycle(daily, "C", 0, 1)
        add_cycle(daily, "D", 1, 4)
        result = derive_leader_maps(daily, {"A", "B", "C", "D"})
        self.assertEqual([x["code"] for x in result["rivals"]["A"]["wins"]], ["B"])
        self.assertEqual(result["rivals"]["A"]["losses"], [])
        self.assertEqual([x["code"] for x in result["rivals"]["B"]["losses"]], ["A"])
        self.assertNotIn("C", result["rivals"], "只到首板的股票不能成为对手")
        self.assertNotIn("D", result["rivals"], "首板日不同不能成为对手")
        row = result["rivals"]["A"]["wins"][0]
        self.assertEqual(row["start_date"], DAYS[0])
        self.assertEqual(row["self_break_date"], DAYS[3])
        self.assertEqual(row["opponent_break_date"], DAYS[2])
        self.assertEqual(row["opponent_max_lb"], 2)

    def test_rivals_same_break_day_is_a_draw(self):
        daily = market()
        add_cycle(daily, "A", 0, 3)
        add_cycle(daily, "B", 0, 3)
        result = derive_leader_maps(daily, {"A", "B"})
        self.assertNotIn("A", result["rivals"])
        self.assertNotIn("B", result["rivals"])

    def test_rivals_active_cycle_beats_already_broken_opponent(self):
        daily = market()
        start = len(DAYS) - 3
        add_cycle(daily, "A", start, 2)
        add_cycle(daily, "B", start, 3)
        result = derive_leader_maps(daily, {"A", "B"})
        self.assertEqual([x["code"] for x in result["rivals"]["A"]["losses"]], ["B"])
        self.assertEqual([x["code"] for x in result["rivals"]["B"]["wins"]], ["A"])
        self.assertIsNone(result["rivals"]["B"]["wins"][0]["self_break_date"])

    def test_rival_results_accumulate_across_shared_cycles(self):
        daily = market()
        add_cycle(daily, "A", 0, 3)
        add_cycle(daily, "B", 0, 2)
        add_cycle(daily, "A", 10, 2)
        add_cycle(daily, "B", 10, 3)
        result = derive_leader_maps(daily, {"A"})
        self.assertEqual(len(result["rivals"]["A"]["wins"]), 1)
        self.assertEqual(len(result["rivals"]["A"]["losses"]), 1)
        self.assertEqual(result["rivals"]["A"]["wins"][0]["code"], "B")
        self.assertEqual(result["rivals"]["A"]["losses"][0]["code"], "B")

    def test_dragon_second_breaks_on_same_day(self):
        daily = market()
        add_cycle(daily, "L", 0, 5)
        add_cycle(daily, "F", 1, 4)
        result = derive_leader_maps(daily, {"L", "F"})
        rows = result["dragon_seconds"]["F"]
        self.assertEqual(rows[0]["match_type"], SECOND_SAME_BREAK)
        self.assertEqual(rows[0]["leader"]["code"], "L")
        self.assertEqual(rows[0]["leader"]["break_date"], DAYS[5])
        self.assertEqual(rows[0]["follower"]["break_date"], DAYS[5])

    def test_dragon_second_catches_up_on_leader_break(self):
        daily = market()
        add_cycle(daily, "L", 0, 5)
        add_cycle(daily, "F", 1, 5)
        result = derive_leader_maps(daily, {"L", "F"})
        rows = result["dragon_seconds"]["F"]
        self.assertEqual(rows[0]["match_type"], SECOND_CATCH_UP)
        self.assertEqual(rows[0]["catch_up_date"], DAYS[5])
        self.assertEqual(rows[0]["follower"]["max_lb"], 5)

    def test_early_break_is_not_dragon_second(self):
        daily = market()
        add_cycle(daily, "L", 0, 5)
        add_cycle(daily, "F", 1, 3)
        result = derive_leader_maps(daily, {"L", "F"})
        self.assertNotIn("F", result["dragon_seconds"])


if __name__ == "__main__":
    unittest.main()
