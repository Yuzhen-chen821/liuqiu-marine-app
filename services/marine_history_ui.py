"""Cached read-only data access and SVG components for the history tab."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache
from html import escape
import math
from pathlib import Path
import threading

import duckdb
import solara
import solara.lab

from services.marine_history import (
    CORE_FIELDS,
    TAIPEI,
    daily_statistics,
    open_history_database,
    query_observations,
    wave_direction_distribution,
    wind_direction_distribution,
)
from services.historical_coastal_analysis import (
    BIN_COLORS,
    BIN_LABELS,
    SCALES_M,
    load_analysis as load_coastal_history_analysis,
)


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DB_PATH = ROOT / "data/processed/marine_history/marine_history.duckdb"
STATION_ID = "46714D"
SECTORS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
METRICS = {
    "wave_height_m": ("浪高", "m"),
    "wave_period_s": ("波浪週期", "s"),
    "wave_direction_deg": ("波向", "°"),
    "wind_speed_ms": ("風速", "m/s"),
    "wind_direction_deg": ("風向", "°"),
    "sea_temperature_c": ("海水溫度", "°C"),
}
_CACHE_LOCK = threading.RLock()


def _path_key(db_path: str | Path) -> str:
    return str(Path(db_path).resolve())


def clear_history_ui_cache() -> None:
    with _CACHE_LOCK:
        _coverage_cached.cache_clear()
        _analysis_cached.cache_clear()


@lru_cache(maxsize=8)
def _coverage_cached(path: str) -> dict[str, object]:
    db_path = Path(path)
    if not db_path.is_file():
        return {"available": False, "error": "歷史海象資料尚未部署，目前沒有可查詢的資料庫。"}
    try:
        with _CACHE_LOCK:
            conn = open_history_database(db_path)
            try:
                count, minimum, maximum = conn.execute(
                    "SELECT COUNT(*), MIN(observed_at), MAX(observed_at) FROM marine_observations WHERE station_id = ?",
                    [STATION_ID],
                ).fetchone()
            finally:
                conn.close()
        if not count:
            return {"available": False, "error": f"資料庫中沒有測站 {STATION_ID} 的觀測紀錄。"}
        return {
            "available": True,
            "count": int(count),
            "minimum": minimum,
            "maximum": maximum,
            "start_date": minimum.astimezone(TAIPEI).date(),
            "end_date": maximum.astimezone(TAIPEI).date(),
        }
    except (OSError, duckdb.Error) as exc:
        return {"available": False, "error": "歷史資料庫目前無法讀取，請稍後再試或聯絡維護者。"}


def get_history_coverage(db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, object]:
    with _CACHE_LOCK:
        return _coverage_cached(_path_key(db_path))


def circular_mean_degrees(values: list[float]) -> float | None:
    if not values:
        return None
    sin_mean = sum(math.sin(math.radians(value)) for value in values) / len(values)
    cos_mean = sum(math.cos(math.radians(value)) for value in values) / len(values)
    if math.isclose(sin_mean, 0.0, abs_tol=1e-14) and math.isclose(cos_mean, 0.0, abs_tol=1e-14):
        return None
    angle = math.degrees(math.atan2(sin_mean, cos_mean)) % 360
    return 0.0 if math.isclose(angle, 360.0, abs_tol=1e-9) else angle


def _expected_hour_slots(start: date, end: date, minimum: datetime, maximum: datetime) -> int:
    selected_start = datetime.combine(start, time.min, TAIPEI)
    selected_last = datetime.combine(end + timedelta(days=1), time.min, TAIPEI) - timedelta(hours=1)
    first = max(selected_start, minimum.astimezone(TAIPEI))
    last = min(selected_last, maximum.astimezone(TAIPEI))
    if last < first:
        return 0
    hours = (last.astimezone(TAIPEI) - first.astimezone(TAIPEI)).total_seconds() / 3600
    return int(round(hours)) + 1


def _summaries(rows: list[dict[str, object]]) -> dict[str, dict[str, object]]:
    result: dict[str, dict[str, object]] = {}
    count = len(rows)
    for field, (label, unit) in METRICS.items():
        values = [float(row[field]) for row in rows if row[field] is not None]
        is_direction = field.endswith("direction_deg")
        result[field] = {
            "label": label,
            "unit": unit,
            "valid": len(values),
            "missing": count - len(values),
            "mean": circular_mean_degrees(values) if is_direction else (sum(values) / len(values) if values else None),
            "min": min(values) if values else None,
            "max": max(values) if values else None,
            "mean_label": "圓形平均" if is_direction else "平均",
        }
    return result


@lru_cache(maxsize=32)
def _analysis_cached(path: str, start_text: str, end_text: str) -> dict[str, object]:
    start = date.fromisoformat(start_text)
    end = date.fromisoformat(end_text)
    if end < start:
        return {"available": False, "error": "結束日期不可早於開始日期。"}
    coverage = _coverage_cached(path)
    if not coverage.get("available"):
        return coverage
    try:
        with _CACHE_LOCK:
            conn = open_history_database(path)
            try:
                end_exclusive = end + timedelta(days=1)
                rows = query_observations(conn, STATION_ID, start.isoformat(), end_exclusive.isoformat())
                daily = daily_statistics(conn, STATION_ID, start.isoformat(), end_exclusive.isoformat())
                wave = wave_direction_distribution(conn, STATION_ID, start.isoformat(), end_exclusive.isoformat())
                wind = wind_direction_distribution(conn, STATION_ID, start.isoformat(), end_exclusive.isoformat())
            finally:
                conn.close()
        expected = _expected_hour_slots(start, end, coverage["minimum"], coverage["maximum"])
        observed = len(rows)
        return {
            "available": True,
            "start_date": start,
            "end_date": end,
            "rows": rows,
            "daily": daily,
            "summary": _summaries(rows),
            "observed_count": observed,
            "expected_slots": expected,
            "time_completeness_pct": 100 * observed / expected if expected else 0.0,
            "wave_rose": {item["sector"]: int(item["observations"]) for item in wave},
            "wind_rose": {item["sector"]: int(item["observations"]) for item in wind},
        }
    except (OSError, duckdb.Error, ValueError) as exc:
        return {"available": False, "error": "歷史資料查詢失敗，請稍後再試或聯絡維護者。"}


def get_history_analysis(start: date | str, end: date | str,
                         db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, object]:
    start_text = start.isoformat() if isinstance(start, date) else str(start)
    end_text = end.isoformat() if isinstance(end, date) else str(end)
    with _CACHE_LOCK:
        return _analysis_cached(_path_key(db_path), start_text, end_text)


def _fmt(value: object, digits: int = 2) -> str:
    if value is None:
        return "—"
    return f"{float(value):.{digits}f}"


def _line_chart_svg(records: list[dict[str, object]], field: str, label: str, unit: str,
                    value_field: str | None = None, *, mobile: bool = False) -> str:
    width, height = (360, 245) if mobile else (760, 260)
    left, right, top, bottom = (46, 10, 18, 38) if mobile else (58, 18, 18, 42)
    inner_w, inner_h = width - left - right, height - top - bottom
    if not records:
        return '<div class="history-empty-chart">所選期間沒有觀測資料。</div>'
    value_key = value_field or field
    pairs: list[tuple[float, float | None]] = []
    timestamps: list[float] = []
    for item in records:
        when = item.get("observed_at") or item.get("period_start")
        if isinstance(when, datetime):
            aware_when = when if when.tzinfo is not None else when.replace(tzinfo=TAIPEI)
            stamp = aware_when.timestamp()
        else:
            stamp = datetime.fromisoformat(str(item.get("observed_at_raw"))).timestamp()
        timestamps.append(stamp)
        raw = item.get(value_key)
        pairs.append((stamp, float(raw) if raw is not None else None))
    values = [v for _, v in pairs if v is not None]
    if not values:
        return f'<div class="history-empty-chart">所選期間「{escape(label)}」全部缺值。</div>'
    ymin, ymax = min(values), max(values)
    pad = max((ymax - ymin) * 0.08, 0.05 if field != "sea_temperature_c" else 0.02)
    ymin -= pad
    ymax += pad
    first, last = timestamps[0], timestamps[-1]
    span = last - first or 1
    x = lambda t: left + (t - first) / span * inner_w
    y = lambda v: top + (ymax - v) / (ymax - ymin) * inner_h
    parts = [f'<svg class="history-chart" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(label)}時間序列圖">']
    for i in range(4):
        value = ymin + (ymax - ymin) * i / 3
        yy = y(value)
        parts.append(f'<line x1="{left}" y1="{yy:.1f}" x2="{width-right}" y2="{yy:.1f}" stroke="#e4edf2"/>')
        parts.append(f'<text x="{left-8}" y="{yy+4:.1f}" text-anchor="end" class="history-axis">{value:.2f}</text>')
    segments: list[list[tuple[float, float]]] = []
    segment: list[tuple[float, float]] = []
    for stamp, value in pairs:
        if value is None:
            if segment:
                segments.append(segment)
                segment = []
        else:
            segment.append((x(stamp), y(value)))
    if segment:
        segments.append(segment)
    for points in segments:
        if len(points) == 1:
            px, py = points[0]
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="2.5" fill="#1463c5"/>')
        else:
            path = " ".join(("M" if i == 0 else "L") + f"{px:.1f},{py:.1f}" for i, (px, py) in enumerate(points))
            parts.append(f'<path d="{path}" fill="none" stroke="#1463c5" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>')
    parts.append(f'<line x1="{left}" y1="{top+inner_h}" x2="{width-right}" y2="{top+inner_h}" stroke="#607985"/>')
    ticks = ((first, "start"), (last, "end")) if mobile else ((first, "start"), ((first + last) / 2, "middle"), (last, "end"))
    for stamp, anchor in ticks:
        dt = datetime.fromtimestamp(stamp, TAIPEI)
        parts.append(f'<text x="{x(stamp):.1f}" y="{height-12}" text-anchor="{anchor}" class="history-axis">{dt:%m/%d %H:%M}</text>')
    parts.append(f'<text x="{width-right}" y="14" text-anchor="end" class="history-unit">{escape(unit)}</text></svg>')
    return "".join(parts)


def _rose_svg(counts: dict[str, int], title: str) -> str:
    total = sum(counts.get(sector, 0) for sector in SECTORS)
    if total == 0:
        return '<div class="history-empty-chart">所選期間沒有有效方向資料。</div>'
    width, height, cx, cy, max_radius = 380, 350, 190, 165, 115
    maximum = max(counts.values()) or 1
    parts = [f'<svg class="history-rose" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(title)}16方位玫瑰圖">']
    for radius in (max_radius / 3, max_radius * 2 / 3, max_radius):
        parts.append(f'<circle cx="{cx}" cy="{cy}" r="{radius:.1f}" fill="none" stroke="#dce7ec" stroke-width="1"/>')
    parts.append(f'<line x1="{cx}" y1="{cy-max_radius-8}" x2="{cx}" y2="{cy+max_radius+8}" stroke="#b6c8d0"/>')
    parts.append(f'<line x1="{cx-max_radius-8}" y1="{cy}" x2="{cx+max_radius+8}" y2="{cy}" stroke="#b6c8d0"/>')
    for index, sector in enumerate(SECTORS):
        count = counts.get(sector, 0)
        if count > 0:
            radius = 12 + (max_radius - 12) * count / maximum
            start = math.radians(index * 22.5 - 11.25)
            finish = math.radians(index * 22.5 + 11.25)
            x1, y1 = cx + radius * math.sin(start), cy - radius * math.cos(start)
            x2, y2 = cx + radius * math.sin(finish), cy - radius * math.cos(finish)
            parts.append(f'<path d="M {cx} {cy} L {x1:.1f} {y1:.1f} A {radius:.1f} {radius:.1f} 0 0 1 {x2:.1f} {y2:.1f} Z" fill="#1976a5" fill-opacity=".78" stroke="#fff" stroke-width="1"><title>{sector}: {count} ({count/total*100:.1f}%)</title></path>')
        label_radius = max_radius + 25
        mid = math.radians(index * 22.5)
        lx, ly = cx + label_radius * math.sin(mid), cy - label_radius * math.cos(mid)
        anchor = "start" if math.sin(mid) > .25 else "end" if math.sin(mid) < -.25 else "middle"
        parts.append(f'<text x="{lx:.1f}" y="{ly+3:.1f}" text-anchor="{anchor}" class="history-sector">{sector}</text>')
    parts.append(f'<text x="{cx}" y="{cy+4}" text-anchor="middle" class="history-rose-center">N={total}</text></svg>')
    return "".join(parts)


def _metrics_html(data: dict[str, object]) -> str:
    rows = []
    for field, item in data["summary"].items():
        mean_name = item["mean_label"]
        note = "方向角度端點" if field.endswith("direction_deg") else ""
        rows.append(
            "<tr>"
            f"<th data-label='指標'>{escape(item['label'])}（{escape(item['unit'])}）</th>"
            f"<td data-label='有效值'>{item['valid']}</td><td data-label='缺值'>{item['missing']}</td>"
            f"<td data-label='平均／圓形平均'>{escape(mean_name)} {_fmt(item['mean'])}{escape(item['unit'])}</td>"
            f"<td data-label='最小'>{_fmt(item['min'])}{escape(item['unit'])}</td>"
            f"<td data-label='最大'>{_fmt(item['max'])}{escape(item['unit'])}</td>"
            f"<td data-label='註記'>{note}</td></tr>"
        )
    return (
        '<div class="history-table-wrap"><table class="history-table"><thead><tr>'
        "<th>指標</th><th>有效值</th><th>缺值</th><th>平均／圓形平均</th><th>最小</th><th>最大</th><th>註記</th>"
        "</tr></thead><tbody>" + "".join(rows) + "</tbody></table></div>"
    )


def _daily_html(daily: list[dict[str, object]]) -> str:
    if not daily:
        return '<div class="history-empty-chart">所選期間沒有每日紀錄。</div>'
    body = []
    for row in daily:
        body.append(
            "<tr>"
            f"<td data-label='日期（臺灣時間）'>{row['period_start']:%Y-%m-%d}</td>"
            f"<td data-label='觀測筆數'>{row['observations']}</td>"
            f"<td data-label='平均浪高 m'>{_fmt(row['mean_wave_height_m'])}</td>"
            f"<td data-label='平均週期 s'>{_fmt(row['mean_wave_period_s'])}</td>"
            f"<td data-label='波向圓形平均 °'>{_fmt(row['circular_mean_wave_direction_deg'],1)}</td>"
            f"<td data-label='平均風速 m/s'>{_fmt(row['mean_wind_speed_ms'])}</td>"
            f"<td data-label='風向圓形平均 °'>{_fmt(row['circular_mean_wind_direction_deg'],1)}</td>"
            f"<td data-label='平均海溫 °C'>{_fmt(row['mean_sea_temperature_c'])}</td></tr>"
        )
    return (
        '<div class="history-table-wrap"><table class="history-table"><thead><tr>'
        "<th>日期（臺灣時間）</th><th>觀測筆數</th><th>平均浪高 m</th><th>平均週期 s</th>"
        "<th>波向圓形平均 °</th><th>平均風速 m/s</th><th>風向圓形平均 °</th><th>平均海溫 °C</th>"
        "</tr></thead><tbody>" + "".join(body) + "</tbody></table></div>"
    )


def _rose_counts_html(counts: dict[str, int]) -> str:
    total = sum(counts.get(sector, 0) for sector in SECTORS)
    cells = []
    for sector in SECTORS:
        number = counts.get(sector, 0)
        pct = 100 * number / total if total else 0
        cells.append(f"<div><b>{sector}</b><span>{number} 筆 · {pct:.1f}%</span></div>")
    return '<div class="rose-counts">' + "".join(cells) + "</div>"


def _raw_table(rows: list[dict[str, object]], page: int, page_size: int = 25) -> str:
    if not rows:
        return '<div class="history-empty-chart">所選期間沒有原始觀測紀錄。</div>'
    visible = rows[page * page_size:(page + 1) * page_size]
    body = []
    for row in visible:
        stamp = row["observed_at"].astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M")
        body.append(
            f"<tr><td data-label='觀測時間（臺灣）'>{stamp}</td>"
            f"<td data-label='浪高 m'>{_fmt(row['wave_height_m'])}</td>"
            f"<td data-label='週期 s'>{_fmt(row['wave_period_s'])}</td>"
            f"<td data-label='波向 °'>{_fmt(row['wave_direction_deg'],1)}</td>"
            f"<td data-label='風速 m/s'>{_fmt(row['wind_speed_ms'])}</td>"
            f"<td data-label='風向 °'>{_fmt(row['wind_direction_deg'],1)}</td>"
            f"<td data-label='海溫 °C'>{_fmt(row['sea_temperature_c'])}</td></tr>"
        )
    start_n = page * page_size + 1
    end_n = page * page_size + len(visible)
    return (
        f'<p class="history-page-range">顯示第 {start_n}–{end_n} 筆，共 {len(rows)} 筆；缺值以「—」表示。</p>'
        '<div class="history-table-wrap"><table class="history-table"><thead><tr>'
        "<th>觀測時間（臺灣）</th><th>浪高 m</th><th>週期 s</th><th>波向 °</th>"
        "<th>風速 m/s</th><th>風向 °</th><th>海溫 °C</th></tr></thead><tbody>"
        + "".join(body) + "</tbody></table></div>"
    )


def _coastal_stack_svg(sites: list[dict[str, object]]) -> str:
    width, height, left, top, bar_width, row_gap, bar_height = 820, 315, 170, 30, 560, 43, 24
    parts = [f'<svg class="history-svg" viewBox="0 0 {width} {height}" role="img" aria-label="六景點歷史波向夾角分組百分比">']
    for row, site in enumerate(sites):
        y = top + row * row_gap
        name = escape(str(site["attraction_name"]))
        parts.append(f'<text x="{left - 10}" y="{y + 17}" text-anchor="end" class="axis-label">{name}</text>')
        x = left
        for index, item in enumerate(site["bins"]):
            segment = bar_width * float(item["percent"]) / 100
            parts.append(f'<rect x="{x:.2f}" y="{y}" width="{segment:.2f}" height="{bar_height}" fill="{BIN_COLORS[index]}"><title>{escape(item["label"])}：{item["count"]} 筆（{item["percent"]:.1f}%）</title></rect>')
            if float(item["percent"]) >= 10:
                parts.append(f'<text x="{x + segment / 2:.2f}" y="{y + 16}" text-anchor="middle" class="bar-label">{item["percent"]:.0f}%</text>')
            x += segment
        parts.append(f'<text x="{left + bar_width + 10}" y="{y + 17}" class="axis-label">N={site["valid_count"]}</text>')
    legend_y = top + len(sites) * row_gap + 5
    x = left
    for index, label in enumerate(BIN_LABELS):
        parts.append(f'<rect x="{x}" y="{legend_y}" width="16" height="16" fill="{BIN_COLORS[index]}"/><text x="{x + 22}" y="{legend_y + 13}" class="axis-label">{escape(label)}</text>')
        x += 155
    parts.append("</svg>")
    return "".join(parts)


def _coastal_stack_mobile_html(sites: list[dict[str, object]]) -> str:
    cards = []
    for site in sites:
        bins = []
        for index, item in enumerate(site["bins"]):
            bins.append(
                f"<div class='coastal-bin'><span><i style='background:{BIN_COLORS[index]}'></i>"
                f"{escape(item['label'])}</span><strong>{item['count']} 筆 · {item['percent']:.1f}%</strong></div>"
            )
        cards.append(
            "<article class='coastal-mobile-card'>"
            f"<h4>{escape(str(site['attraction_name']))}</h4>"
            f"<p>有效觀測 N={site['valid_count']}</p>"
            + "".join(bins) + "</article>"
        )
    return "<div class='coastal-mobile-cards'>" + "".join(cards) + "</div>"


def _coastal_stats_html(sites: list[dict[str, object]]) -> str:
    head = "<div class='history-table-wrap'><table class='history-table coastal-stats-table'><thead><tr><th>景點</th><th>有效 N</th>"
    head += "".join(f"<th>{escape(label)} 筆／%</th>" for label in BIN_LABELS)
    head += "<th>平均夾角 °</th><th>中位夾角 °</th></tr></thead><tbody>"
    body = []
    for site in sites:
        bins = "".join(
            f"<td data-label='{escape(label)} 筆／%'>{item['count']}／{item['percent']:.1f}%</td>"
            for label, item in zip(BIN_LABELS, site["bins"])
        )
        body.append(
            f"<tr><th data-label='景點'>{escape(str(site['attraction_name']))}</th>"
            f"<td data-label='有效 N'>{site['valid_count']}</td>{bins}"
            f"<td data-label='平均夾角 °'>{_fmt(site['mean_angle_deg'])}</td>"
            f"<td data-label='中位夾角 °'>{_fmt(site['median_angle_deg'])}</td></tr>"
        )
    return head + "".join(body) + "</tbody></table></div>"


def _angle_history_svg(site: dict[str, object], *, mobile: bool = False) -> str:
    series = site["series"]
    if not series:
        return '<div class="history-empty-chart">所選期間沒有有效波向資料。</div>'
    width, height, left, right, top, bottom = (360, 270, 42, 10, 24, 42) if mobile else (900, 300, 55, 20, 25, 45)
    plot_w, plot_h = width - left - right, height - top - bottom
    numeric = [item["observed_at"].timestamp() for item in series]
    min_x, max_x = min(numeric), max(numeric)
    if min_x == max_x:
        max_x = min_x + 1
    points = []
    for stamp, item in zip(numeric, series):
        x = left + plot_w * (stamp - min_x) / (max_x - min_x)
        y = top + plot_h * (180 - float(item["angle_deg"])) / 180
        points.append((x, y, item))
    parts = [f'<svg class="history-svg" viewBox="0 0 {width} {height}" role="img" aria-label="{escape(site["attraction_name"])}歷史波向與海岸朝向最小夾角">']
    for tick in (0, 45, 90, 135, 180):
        y = top + plot_h * (180 - tick) / 180
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{width-right}" y2="{y:.1f}" class="grid-line"/><text x="{left-8}" y="{y+4:.1f}" text-anchor="end" class="axis-label">{tick}°</text>')
    segments: list[list[tuple[float, float, dict[str, object]]]] = []
    for point in points:
        if not segments or (point[2]["observed_at"] - segments[-1][-1][2]["observed_at"]).total_seconds() > 5400:
            segments.append([])
        segments[-1].append(point)
    for segment in segments:
        if len(segment) > 1:
            parts.append('<polyline fill="none" stroke="#1769aa" stroke-width="1.5" points="' + " ".join(f"{x:.2f},{y:.2f}" for x, y, _ in segment) + '"/>')
    for x, y, item in points:
        stamp = item["observed_at"]
        when = stamp.astimezone(TAIPEI).isoformat(timespec="minutes") if stamp.tzinfo else str(stamp)
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="2.3"><title>{escape(when)}；波向 {item["wave_direction_deg"]:.1f}°；最小夾角 {item["angle_deg"]:.1f}°</title></circle>')
    first = series[0]["observed_at"].astimezone(TAIPEI)
    last = series[-1]["observed_at"].astimezone(TAIPEI)
    parts.append(f'<text x="{left}" y="{height-10}" text-anchor="start" class="axis-label">{first:%m/%d}</text>')
    parts.append(f'<text x="{width-right}" y="{height-10}" text-anchor="end" class="axis-label">{last:%m/%d}</text>')
    parts.append("</svg>")
    return "".join(parts)


@solara.component
def HistoricalCoastalComparison(start_date: date, end_date: date):
    scale, set_scale = solara.use_state(100)
    selected_name, set_selected_name = solara.use_state("花瓶岩")
    try:
        data = load_coastal_history_analysis(start_date, end_date)
    except (OSError, ValueError, duckdb.Error) as exc:
        solara.Warning(f"歷史波向與海岸朝向分析無法載入：{exc}")
        return
    sites = data["scales"][scale]
    names = [str(site["attraction_name"]) for site in sites]
    if selected_name not in names:
        selected_name = names[0]
    selected = next(site for site in sites if site["attraction_name"] == selected_name)
    solara.Markdown("### 歷史波向與海岸朝向比較")
    solara.Markdown(
        f"期間 **{start_date} 至 {end_date}**；46714D 有效波向 **N={data['valid_wave_direction_count']}**。"
        "夾角為 CWA 波浪來向與景點代理向海法線的 0–180° 最小夾角。"
    )
    solara.Select(label="海岸取樣尺度", values=list(SCALES_M), value=scale, on_value=set_scale)
    solara.Markdown("#### 六景點夾角分組（100% 堆疊）")
    solara.Markdown(f"每景點百分比分母為該列有效配對 N={data['valid_wave_direction_count']}；波向缺值已排除。")
    solara.Markdown(
        "<div class='chart-variants'>"
        f"<div class='chart-desktop'>{_coastal_stack_svg(sites)}</div>"
        f"<div class='chart-mobile'>{_coastal_stack_mobile_html(sites)}</div>"
        "</div>"
    )
    solara.Markdown(_coastal_stats_html(sites))
    solara.Select(label="歷史夾角時間序列景點", values=names, value=selected_name, on_value=set_selected_name)
    solara.Markdown(f"#### {escape(selected_name)}歷史夾角（{scale} m）")
    solara.Markdown(
        "<div class='chart-variants'>"
        f"<div class='chart-desktop'>{_angle_history_svg(selected)}</div>"
        f"<div class='chart-mobile'>{_angle_history_svg(selected, mobile=True)}</div>"
        "</div>"
    )
    solara.Markdown("#### 50、100、200 公尺尺度敏感度")
    sensitivity = [next(item for item in data["scales"][scale_item] if item["attraction_name"] == selected_name) for scale_item in SCALES_M]
    solara.Markdown(_coastal_stats_html(sensitivity))
    solara.Markdown(
        "資料來源：交通部中央氣象署，2026 年海象監測資料 O-B0075-002（30天浮標站與潮位站海況監測資料，浮標 46714D）；"
        "政府資料開放平臺資料集 122138，依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)使用。"
        "另使用 V3.2 六景點代理海岸朝向成果。"
        "海岸朝向取自 2019 年鄉鎮行政區面外環，不是實測岸線；觀測約 30 天且來自單一浮標。"
        "夾角只描述方向幾何關係，不建立危險／安全分級，也不代表波浪實際抵岸方向或景點海況。"
    )


@solara.component
def HistoryTab():
    coverage = get_history_coverage()
    fallback = date.today()
    start_date, set_start_date = solara.use_state(coverage.get("start_date", fallback))
    end_date, set_end_date = solara.use_state(coverage.get("end_date", fallback))
    scale, set_scale = solara.use_state("逐時")
    raw_page, set_raw_page = solara.use_state(0)
    if not coverage.get("available"):
        solara.Warning(str(coverage.get("error", "歷史資料庫暫不可用。")))
        solara.Markdown("歷史分析頁只查詢本機 DuckDB，不會呼叫即時海象、潮汐或長浪 API。")
        return

    minimum = coverage["start_date"].isoformat()
    maximum = coverage["end_date"].isoformat()

    solara.Markdown("## 歷史海象分析")
    solara.Markdown(
        f"資料庫測站 **{STATION_ID}**；可用期間 **{coverage['start_date']} 至 {coverage['end_date']}**。"
        "資料為中央氣象署 O-B0075-002 歷史觀測；缺值保留，未補 0、未插值。查詢僅讀本機資料庫。"
    )
    solara.Markdown(
        "資料來源：交通部中央氣象署，2026 年海象監測資料 O-B0075-002；"
        "[政府資料開放平臺資料集 122138](https://data.gov.tw/dataset/122138)，"
        "依[政府資料開放授權條款第 1 版](https://data.gov.tw/license)使用。"
    )
    with solara.Div(classes=["history-controls"]):
        solara.lab.InputDate(start_date, on_value=set_start_date, label="開始日期", min_date=minimum, max_date=maximum)
        solara.lab.InputDate(end_date, on_value=set_end_date, label="結束日期", min_date=minimum, max_date=maximum)
        solara.Select(label="時間尺度", values=["逐時", "每日統計"], value=scale, on_value=set_scale)
    if start_date is None or end_date is None:
        solara.Warning("請選擇開始日期與結束日期。")
        return
    if end_date < start_date:
        solara.Warning("結束日期不可早於開始日期。")
        return
    data = get_history_analysis(start_date, end_date)
    if not data.get("available"):
        solara.Warning(str(data.get("error", "歷史資料查詢失敗。")))
        return
    rows = data["rows"]
    solara.Markdown(
        f"**觀測筆數：** {data['observed_count']}　"
        f"**時間完整率：** {data['observed_count']} / {data['expected_slots']} 個預期逐時時次"
        f"（{data['time_completeness_pct']:.1f}%）　"
        f"**欄位完整率另按各欄有效值計算**"
    )
    solara.Markdown("### 指標摘要")
    solara.Markdown(_metrics_html(data))
    solara.Markdown("方向平均為圓形平均；方向最小／最大只列觀測角度端點，不代表方向分布範圍。")

    plot_rows: list[dict[str, object]]
    plot_fields: dict[str, tuple[str, str]]
    if scale == "逐時":
        plot_rows = rows
        plot_fields = {
            "wave_height_m": ("浪高", "m"),
            "wave_period_s": ("波浪週期", "s"),
            "wind_speed_ms": ("風速", "m/s"),
            "sea_temperature_c": ("海水溫度", "°C"),
        }
        value_fields = {field: field for field in plot_fields}
    else:
        plot_rows = data["daily"]
        plot_fields = {
            "wave_height_m": ("每日平均浪高", "m"),
            "wave_period_s": ("每日平均波浪週期", "s"),
            "wind_speed_ms": ("每日平均風速", "m/s"),
            "sea_temperature_c": ("每日平均海水溫度", "°C"),
        }
        value_fields = {
            "wave_height_m": "mean_wave_height_m",
            "wave_period_s": "mean_wave_period_s",
            "wind_speed_ms": "mean_wind_speed_ms",
            "sea_temperature_c": "mean_sea_temperature_c",
        }
    solara.Markdown("### 海象時間序列")
    with solara.Div(classes=["history-chart-grid"]):
        for field, (label, unit) in plot_fields.items():
            with solara.Div(classes=["history-panel"]):
                solara.Markdown(f"#### {label}")
                solara.Markdown(
                    "<div class='chart-variants'>"
                    f"<div class='chart-desktop'>{_line_chart_svg(plot_rows, field, label, unit, value_fields[field])}</div>"
                    f"<div class='chart-mobile'>{_line_chart_svg(plot_rows, field, label, unit, value_fields[field], mobile=True)}</div>"
                    "</div>"
                )

    solara.Markdown("### 波向與風向玫瑰圖")
    solara.Markdown("每個扇區為 16 方位之一；半徑依該扇區筆數縮放。百分比的分母是該圖有效方向筆數，不是全部觀測時次。")
    with solara.Div(classes=["history-rose-grid"]):
        for title, key in (("波向（來源方向）", "wave_rose"), ("風向（來源方向）", "wind_rose")):
            counts = data[key]
            denominator = sum(counts.values())
            with solara.Div(classes=["history-panel"]):
                solara.Markdown(f"#### {title}　有效資料 N={denominator}；百分比分母 N={denominator}")
                solara.Markdown(_rose_svg(counts, title))
                solara.Markdown(_rose_counts_html(counts))

    HistoricalCoastalComparison(start_date, end_date)

    solara.Markdown("### 每日統計")
    solara.Markdown("每日方向使用圓形平均；每天筆數與各指標有效值數可由摘要表核對。")
    solara.Markdown(_daily_html(data["daily"]))

    solara.Markdown("### 原始觀測紀錄")
    page_count = max(1, math.ceil(len(rows) / 25))
    raw_page = min(raw_page, page_count - 1)
    solara.Markdown(_raw_table(rows, raw_page))
    with solara.Div(classes=["history-pagination"]):
        solara.Button("上一頁", on_click=lambda: set_raw_page(max(0, raw_page - 1)), disabled=raw_page == 0, outlined=True)
        solara.Text(f"第 {raw_page + 1} / {page_count} 頁")
        solara.Button("下一頁", on_click=lambda: set_raw_page(min(page_count - 1, raw_page + 1)), disabled=raw_page >= page_count - 1, outlined=True)

