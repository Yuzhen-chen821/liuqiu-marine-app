from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest

from services.marine_history import (
    Observation,
    ParsedSource,
    daily_statistics,
    initialize_database,
    ingest_source,
    monthly_statistics,
    query_observations,
    wave_direction_distribution,
)


def record(at: str, wave_height: float | None, wave_dir: float | None = 359.0,
           wind_dir: float | None = 1.0) -> Observation:
    return Observation(
        "46714D", at, datetime.fromisoformat(at), wave_height, 5.0, wave_dir,
        2.0, wind_dir, 26.0, '{"fixture":true}',
    )


class MarineHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp.name) / "history.duckdb"
        self.conn = initialize_database(self.db_path)
        self.source = Path(self.temp.name) / "fixture.xml"
        self.source.write_text("fixture source", encoding="utf-8")

    def tearDown(self):
        self.conn.close()
        self.temp.cleanup()

    def ingest(self, product: str, records: tuple[Observation, ...], sent: str | None = None):
        source_sent = datetime.fromisoformat(sent) if sent else None
        return ingest_source(self.conn, self.source, ParsedSource(product, records, source_sent))

    def test_reingest_is_idempotent_and_records_batches(self):
        observations = (record("2026-12-01T00:00:00+08:00", 0.5), record("2026-12-01T01:00:00+08:00", None))
        first = self.ingest("O-B0075-002", observations, "2026-12-02T00:00:00+08:00")
        second = self.ingest("O-B0075-002", observations, "2026-12-02T00:00:00+08:00")
        self.assertEqual(first["inserted"], 2)
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM marine_observations").fetchone()[0], 2)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM observation_ingest_runs").fetchone()[0], 2)
        self.assertIsNone(query_observations(self.conn, "46714D", "2026-12-01", "2026-12-02")[1]["wave_height_m"])

    def test_preferred_source_wins_and_conflict_is_audited(self):
        old = record("2026-12-01T00:00:00+08:00", None, None, None)
        new = record("2026-12-01T00:00:00+08:00", 0.9, 180.0, 319.0)
        self.ingest("O-B0075-002", (new,), "2026-12-02T00:00:00+08:00")
        result = self.ingest("O-B0075-001", (old,), "2026-12-01T00:00:00+08:00")
        self.assertEqual(result["conflicts"], 1)
        row = query_observations(self.conn, "46714D", "2026-12-01", "2026-12-02")[0]
        self.assertEqual(row["wave_height_m"], 0.9)
        self.assertEqual(row["source_product_code"], "O-B0075-002")
        self.ingest("O-B0075-001", (old,), "2026-12-01T00:00:00+08:00")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM observation_revisions").fetchone()[0], 1)

    def test_parameterized_time_filter_is_timezone_aware_and_half_open(self):
        self.ingest("O-B0075-002", (
            record("2026-12-01T00:00:00+08:00", 0.5),
            record("2026-12-01T01:00:00+08:00", 0.6),
        ), "2026-12-02T00:00:00+08:00")
        rows = query_observations(self.conn, "46714D", "2026-11-30T16:00:00Z", "2026-12-01T01:00:00+08:00")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["wave_height_m"], 0.5)
        with self.assertRaises(ValueError):
            query_observations(self.conn, "46714D", "2026-12-01T00:00:00", "2026-12-02T00:00:00+08:00")

    def test_daily_monthly_and_circular_statistics(self):
        self.ingest("O-B0075-002", (
            record("2026-12-01T00:00:00+08:00", 0.5, 359.0, 359.0),
            record("2026-12-01T01:00:00+08:00", 0.7, 1.0, 1.0),
        ), "2026-12-02T00:00:00+08:00")
        daily = daily_statistics(self.conn, "46714D", "2026-12-01", "2026-12-02")
        monthly = monthly_statistics(self.conn, "46714D", "2026-12-01", "2027-01-01")
        self.assertEqual(daily[0]["observations"], 2)
        self.assertEqual(monthly[0]["observations"], 2)
        self.assertLess(min(daily[0]["circular_mean_wave_direction_deg"], 360 - daily[0]["circular_mean_wave_direction_deg"]), 1e-8)

    def test_station_parameter_cannot_inject_sql(self):
        self.ingest("O-B0075-002", (record("2026-12-01T00:00:00+08:00", 0.5),), "2026-12-02T00:00:00+08:00")
        rows = query_observations(self.conn, "46714D' OR 1=1 --", "2026-12-01", "2026-12-02")
        self.assertEqual(rows, [])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM marine_observations").fetchone()[0], 1)

    def test_wave_direction_bins_include_wraparound_north(self):
        self.ingest("O-B0075-002", (
            record("2026-12-01T00:00:00+08:00", 0.5, 359.0),
            record("2026-12-01T01:00:00+08:00", 0.6, 1.0),
        ), "2026-12-02T00:00:00+08:00")
        result = wave_direction_distribution(self.conn, "46714D", "2026-12-01", "2026-12-02")
        self.assertEqual(result, [{"sector": "N", "observations": 2}])


if __name__ == "__main__":
    unittest.main(verbosity=2)
