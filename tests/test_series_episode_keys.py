import unittest
from collections import Counter

from web.grouping import (assign_episode_labels, auto_group_plan, episode_identity,
                          label_episode_key, order_series, series_key)


class EpisodeKeyTests(unittest.TestCase):
    def setUp(self):
        self.codes = [1, 2, 2, 2, 1, 1, 1]
        self.rows = [
            {"file_id": str(i), "name": f"Maulana Ki Masti BTS{n} | {tag} | MoodXVip mkv"}
            for i, (n, tag) in enumerate(zip(self.codes, ("Sky", "Sky", "UnTuch", "H2H", "UnTuch", "Other", "FreeMasx")))
        ]
        self.group = {"file_ids": [r["file_id"] for r in self.rows],
                      "files": [{"id": r["file_id"], "name": r["name"]} for r in self.rows]}
        self.labels = [{"id": str(i), "label": f"E{n:02d}"} for i, n in enumerate(self.codes)]

    def counts(self):
        return Counter(row["episode_detected_label"] for row in order_series(self.rows, self.group))

    def test_bts_variants(self):
        self.assertEqual(self.counts(), {"E01": 4, "E02": 3})
        plans = auto_group_plan(self.rows)
        self.assertEqual([(p["kind"], len(p["items"])) for p in plans], [("series", 7)])
        self.assertNotEqual(series_key("Show BTS1"), series_key("Show E01"))

    def test_legacy_bts_is_one_manual_special_separate_from_e01(self):
        labels = ["E01", "E01", "BTS", " bts "]
        rows = [{"file_id": str(i), "name": name} for i, name in enumerate(
            ["Show Sky", "Show UnTuch", "Show BTS Sky", "Show BTS UnTuch", "Other BTS"])]
        group = {"episode_labels": [{"id": str(i), "label": label} for i, label in enumerate(labels)]}
        self.assertEqual([r["episode_detected_label"] for r in order_series(rows, group)],
                         ["E01", "E01", "BTS", "BTS", ""])
        self.assertEqual(label_episode_key("BTS"), "BTS")
        self.assertFalse(label_episode_key("Show BTS"))

    def test_manual_overrides_and_legacy_labels(self):
        for row in self.rows:
            row["name"] = "Wrong E09"
        self.group["episode_labels"] = self.labels
        self.assertEqual(self.counts(), {"E01": 4, "E02": 3})
        self.group["files"] = assign_episode_labels(self.group, self.labels)
        self.assertEqual(len(self.group["files"]), 7)
        self.assertEqual(self.counts(), {"E01": 4, "E02": 3})

    def test_move_rename_and_reset(self):
        labels = [{"id": "0", "label": "Part 2"}]
        self.group["files"] = assign_episode_labels(self.group, labels)
        self.group["episode_labels"] = labels
        self.assertEqual(self.counts(), {"E01": 3, "E02": 4})
        renamed = [{"id": "0", "label": "Finale"}]
        self.group["files"] = assign_episode_labels(self.group, renamed)
        self.group["episode_labels"] = renamed
        self.assertEqual(self.counts(), {"E01": 3, "E02": 4})
        self.group["files"] = assign_episode_labels(self.group, [])
        self.group["episode_labels"] = []
        self.assertEqual(self.counts(), {"E01": 4, "E02": 3})

    def test_seasons_ranges_and_titles(self):
        for label in ("1", "ep01", "E1", "Episode 1", "Part 01", "BTS1"):
            self.assertEqual(label_episode_key(label), "E01")
        self.assertNotEqual(label_episode_key("S01E01"), label_episode_key("S02E01"))
        for label in ("Season finale", "Title E02", "E01-02", "2025", "1080p"):
            self.assertFalse(label_episode_key(label))
        for name in ("BTS1-2", "Show BTS1 BTS2", "Show BTS1080p", "Show 2024"):
            self.assertFalse(episode_identity(name))
