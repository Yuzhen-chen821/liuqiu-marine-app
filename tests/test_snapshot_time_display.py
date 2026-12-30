import unittest

from app import snapshot_capture_display


class SnapshotTimeDisplayTests(unittest.TestCase):
    def test_manifest_retrieval_time_is_labeled_as_source_capture(self):
        label = snapshot_capture_display({
            "snapshot_retrieved_at": "2026-12-25T09:07:34+00:00",
            "snapshot_file_modified_at": "2026-12-30T01:00:00+08:00",
        })
        self.assertIn("2026/12/25", label)
        self.assertIn("manifest retrieved_at", label)
        self.assertNotIn("檔案修改時間", label)

    def test_file_modification_time_is_never_labeled_as_capture_time(self):
        label = snapshot_capture_display({
            "snapshot_retrieved_at": None,
            "snapshot_file_modified_at": "2026-12-30T01:00:00+08:00",
        })
        self.assertIn("未提供", label)
        self.assertIn("檔案修改時間", label)
        self.assertIn("不是來源擷取時間", label)

    def test_missing_both_times_is_explicit(self):
        self.assertEqual(snapshot_capture_display({}), "未提供")


if __name__ == "__main__":
    unittest.main()
