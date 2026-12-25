"""小琉球海象與海岸遊憩安全監控平台。"""
import json
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import solara
from ipyleaflet import DrawControl, FullScreenControl, GeoJSON, LayersControl, ScaleControl, TileLayer, WidgetControl
from leafmap.leafmap import Map as LeafmapMap
from services.marine_api import get_marine_data
from services.tide_api import get_tide_data, upcoming_events
from services.wave_watch_api import API_URL_DEFAULT as WAVE_WATCH_API_URL, get_wave_watch_data
from services.spatial_analysis import analyze_spatial_data

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data" / "processed"


def load_geojson(filename):
    with (DATA_DIR / filename).open(encoding="utf-8") as file:
        return json.load(file)


# 模組載入時讀取一次；元件重繪不會重新讀檔。
ATTRACTIONS = load_geojson("attractions.geojson")
STATIONS = load_geojson("stations.geojson")
CORAL = load_geojson("coral_monitoring.geojson")
SPATIAL_ANALYSIS = analyze_spatial_data()
ATTRACTION_BY_ID = {feature["properties"]["id"]: feature for feature in ATTRACTIONS["features"]}
ATTRACTION_IDS = list(ATTRACTION_BY_ID)
READ_COUNTS = {"attractions": 1, "stations": 1, "coral": 1}

BASEMAP_URL = "https://wmts.nlsc.gov.tw/wmts/EMAP/default/EPSG:3857/{z}/{y}/{x}"
BASEMAP_ATTRIBUTION = '底圖：<a href="https://maps.nlsc.gov.tw/">內政部國土測繪中心</a>'


def marker_style(color, radius=8):
    return {"color": color, "fillColor": color, "fillOpacity": 0.92, "weight": 2, "radius": radius}


def show_value(value, unit):
    return "暫無資料" if value is None else f"{value:g} {unit}"


def event_time(value):
    if not value:
        return "未提供"
    return datetime.fromisoformat(value).astimezone(ZoneInfo("Asia/Taipei")).strftime("%Y/%m/%d %H:%M:%S")


def event_height(event):
    if not event or event.get("height_cm") is None:
        return "暫無資料"
    return f"{event['height_cm']:g} cm"


def wave_status(snapshot):
    if snapshot.get("stale"):
        return "資料過期，顯示最後一次有效資料"
    if not snapshot.get("data"):
        if "尚未設定" in (snapshot.get("last_error") or ""):
            return "尚未設定 TDX 憑證或服務網址"
        return "目前沒有可用資料"
    if not snapshot["data"].get("liuqiu_monitoring"):
        return "資料中未匹配到小琉球監測點"
    return "資料已取得"


def wave_feature_collection(snapshot):
    data = snapshot.get("data") or {}
    geojson = data.get("geojson") or {}
    return {
        "type": "FeatureCollection",
        "features": [feature for feature in geojson.get("features", [])
                     if "小琉球" in str((feature.get("properties") or {}).get("name", ""))],
    }


def tide_chart_svg(events, now=None):
    """繪製未來 48 小時實際事件點，每 6 小時刻度並顯示零潮高基準線。"""
    if not events:
        return "<div class='tide-chart-empty'>未來 48 小時沒有可顯示的預報事件。</div>"
    tz = ZoneInfo("Asia/Taipei")
    now = (now or datetime.now(tz)).astimezone(tz)
    end = now + timedelta(hours=48)
    width, height = 960, 300
    left, right, top, bottom = 86, 24, 24, 64
    plot_width, plot_height = width - left - right, height - top - bottom
    values = [event["height_cm"] for event in events if event.get("height_cm") is not None]
    low = min([0, *values])
    high = max([0, *values])
    if low == high:
        low, high = low - 1, high + 1
    pad = max((high - low) * 0.12, 1)
    low, high = low - pad, high + pad
    parts = [f"<svg class='tide-chart' viewBox='0 0 {width} {height}' role='img' aria-label='未來48小時滿潮與乾潮事件點圖'>"]
    for index in range(4):
        y = top + plot_height * index / 3
        value = high - (high - low) * index / 3
        parts.append(f"<line x1='{left}' y1='{y:.1f}' x2='{width-right}' y2='{y:.1f}' stroke='#dce8ee'/>" )
        parts.append(f"<text x='{left-8}' y='{y+4:.1f}' text-anchor='end' font-size='11' fill='#526c7a'>{value:.0f}</text>")
    zero_y = top + (high / (high - low)) * plot_height
    parts.append(f"<line x1='{left}' y1='{zero_y:.1f}' x2='{width-right}' y2='{zero_y:.1f}' stroke='#58717d' stroke-dasharray='5 4' stroke-width='1.5'/>")
    parts.append(f"<text x='{width-right-3}' y='{zero_y-5:.1f}' text-anchor='end' font-size='10' fill='#526c7a'>0 cm</text>")
    parts.append(f"<text x='16' y='{top + plot_height/2:.1f}' transform='rotate(-90 16 {top + plot_height/2:.1f})' text-anchor='middle' font-size='12' fill='#526c7a'>潮高（cm，相對當地平均海平面）</text>")
    for tick in range(0, 49, 6):
        x = left + plot_width * tick / 48
        label = (now + timedelta(hours=tick)).strftime("%m/%d %H:%M")
        parts.append(f"<line x1='{x:.1f}' y1='{top+plot_height}' x2='{x:.1f}' y2='{top+plot_height+4}' stroke='#647b86'/>")
        parts.append(f"<text x='{x:.1f}' y='{height-20}' text-anchor='middle' font-size='10' fill='#344f5d'>{label}</text>")
    for event in events:
        dt = datetime.fromisoformat(event["datetime"]).astimezone(tz)
        x = left + (dt - now).total_seconds() / (48 * 3600) * plot_width
        value = event.get("height_cm")
        y = top + (high - value) / (high - low) * plot_height if value is not None else top + plot_height / 2
        color = "#1687d9" if event["tide"] == "滿潮" else "#e07829"
        label = "滿" if event["tide"] == "滿潮" else "乾"
        tip = escape(f"{event_time(event['datetime'])} {event['tide']} {event_height(event)}")
        parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='5' fill='{color}'><title>{tip}</title></circle>")
        parts.append(f"<text x='{x:.1f}' y='{max(y-9, 12):.1f}' text-anchor='middle' font-size='11' font-weight='bold' fill='{color}'>{label}</text>")
    parts.append("</svg>")
    return "".join(parts)


def create_map(feature):
    base = TileLayer(url=BASEMAP_URL, name="國土測繪中心通用電子地圖", attribution=BASEMAP_ATTRIBUTION)
    props = feature["properties"]
    map_widget = LeafmapMap(center=(props["latitude"], props["longitude"]), zoom=14, basemap=base)
    map_widget.layout.width = "100%"
    map_widget.layout.min_width = "0px"
    map_widget.layout.max_width = "100%"
    map_widget.layout.height = "525px"
    # 清除 Leafmap 建立的編輯工具與同類重複控制項，再各加一個必要控制項。
    for control in list(map_widget.controls):
        if isinstance(control, (DrawControl, WidgetControl, FullScreenControl, ScaleControl, LayersControl)):
            map_widget.remove_control(control)
    map_widget.add_control(FullScreenControl(position="topleft"))
    map_widget.add_control(ScaleControl(position="bottomleft", imperial=False))
    map_widget.add_control(LayersControl(position="topright"))
    return map_widget


@solara.component
def MarineTab(snapshot, tide_snapshot, set_snapshot, wave_snapshot, navigate_wave):
    data = snapshot.get("data") or {}
    tide_data = tide_snapshot.get("data") or {}
    next_tides = upcoming_events(tide_data)
    high, low = next_tides["next_high"], next_tides["next_low"]
    if snapshot.get("stale"):
        solara.Warning(f"海象資料已過期；浮標觀測時間：{event_time(data.get('observed_at'))}；{snapshot.get('last_error') or ''}")
    elif snapshot.get("data"):
        solara.Info(f"浮標觀測時間：{event_time(data.get('observed_at'))}｜API 最後成功擷取：{event_time(snapshot.get('last_successful_fetch_at'))}")
    else:
        solara.Warning("目前無法取得即時海象資料；六項欄位顯示暫無資料。" + (f"原因：{snapshot.get('last_error')}" if snapshot.get("last_error") else ""))
    solara.Markdown(
        "<div class='marine-weather-grid'>"
        f"<div class='weather-card'><small>浪高</small><strong>{show_value(data.get('wave_height_m'), 'm')}</strong></div>"
        f"<div class='weather-card'><small>波浪週期</small><strong>{show_value(data.get('wave_period_s'), 's')}</strong></div>"
        f"<div class='weather-card'><small>波向</small><strong>{show_value(data.get('wave_direction_deg'), '°')} {data.get('wave_direction_text') or ''}</strong></div>"
        f"<div class='weather-card'><small>風速</small><strong>{show_value(data.get('wind_speed_ms'), 'm/s')}</strong></div>"
        f"<div class='weather-card'><small>風向</small><strong>{show_value(data.get('wind_direction_deg'), '°')} {data.get('wind_direction_text') or ''}</strong></div>"
        f"<div class='weather-card'><small>海水溫度</small><strong>{show_value(data.get('sea_temperature_c'), '°C')}</strong></div>"
        "</div>"
    )
    solara.Markdown("### 下一次潮汐")
    solara.Markdown(
        "<div class='summary-grid'>"
        f"<div class='summary-card'>下一次滿潮<strong>{event_time(high.get('datetime')) if high else '暫無資料'}</strong>{event_height(high)}</div>"
        f"<div class='summary-card'>下一次乾潮<strong>{event_time(low.get('datetime')) if low else '暫無資料'}</strong>{event_height(low)}</div>"
        "</div>"
    )
    solara.Button("更新即時海象", on_click=lambda: set_snapshot(get_marine_data(force_refresh=True)), color="primary")
    wave_data = (wave_snapshot.get("data") or {}).get("liuqiu_monitoring")
    raw_status = wave_data.get("raw_status_text") if wave_data else None
    if wave_snapshot.get("stale"):
        summary_status = escape(f"{wave_status(wave_snapshot)}｜{raw_status or '原始狀態未提供'}")
    else:
        summary_status = escape(raw_status) if raw_status else ("原始狀態未提供" if wave_data else escape(wave_status(wave_snapshot)))
    values = ""
    if wave_data:
        height = wave_data.get("maximum_significant_wave_height_m")
        period = wave_data.get("period_s")
        values = f"｜最大示性浪高：{'暫無資料' if height is None else f'{height:g} m'}｜週期：{'暫無資料' if period is None else f'{period:g} s'}"
    solara.Markdown(f"### 長浪監測摘要\n<div class='wave-summary-card'><strong>{summary_status}</strong>{values}</div>")
    solara.Button("查看長浪監測詳細資料", on_click=navigate_wave, outlined=True)
    solara.Markdown(
        f"資料來源：中央氣象署 O-B0075-001｜最後擷取：{event_time(snapshot.get('last_successful_fetch_at'))}｜API 呼叫 {snapshot.get('counts', {}).get('attempts', 0)} 次。"
        "海象是浮標位置觀測，不代表岸際狀況，也不構成下水安全判斷。"
    )


@solara.component
def MapTab(selected_id, set_selected_id, show_attractions, set_show_attractions,
           show_station, set_show_station, show_coral, set_show_coral,
           show_wave_watch, set_show_wave_watch, wave_snapshot, wave_selected, set_wave_selected):
    selected = ATTRACTION_BY_ID[selected_id]
    props = selected["properties"]
    with solara.Div(classes=["map-layout"]):
        with solara.Div(classes=["panel-card", "map-panel"]):
            solara.Markdown("### 小琉球互動地圖")
            with solara.Div(classes=["layer-controls"]):
                solara.Checkbox(label=f"海岸景點（{len(ATTRACTIONS['features'])}）", value=show_attractions, on_value=set_show_attractions)
                solara.Checkbox(label=f"海象浮標（{len(STATIONS['features'])}）", value=show_station, on_value=set_show_station)
                solara.Checkbox(label=f"珊瑚監測（{len(CORAL['features'])}）", value=show_coral, on_value=set_show_coral)
                solara.Checkbox(label=f"長浪監測（{len(wave_feature_collection(wave_snapshot)['features'])}）", value=show_wave_watch, on_value=set_show_wave_watch)
            map_widget = create_map(selected)
            def handle_click(**kwargs):
                clicked = (kwargs.get("feature") or {}).get("properties", {}).get("id")
                if clicked in ATTRACTION_BY_ID:
                    set_selected_id(clicked)
            if show_attractions:
                map_widget.add(GeoJSON(data=ATTRACTIONS, name="海岸遊憩景點", point_style=marker_style("#1687d9", 9), on_click=handle_click))
            if show_station:
                map_widget.add(GeoJSON(data=STATIONS, name="海象觀測浮標", point_style=marker_style("#f28c28", 11)))
            wave_geojson = wave_feature_collection(wave_snapshot)
            if show_wave_watch and wave_geojson["features"]:
                # TDX 小琉球點僅比 CWA 站表點略偏移；較小藍點覆在橘色外圈上，保留雙方原始座標。
                wave_style = {"color": "#ffffff", "fillColor": "#6f42c1", "fillOpacity": 1, "weight": 2, "radius": 7}
                map_widget.add(GeoJSON(
                    data=wave_geojson,
                    name="長浪監測（TDX）",
                    point_style=wave_style,
                    on_click=lambda **kwargs: set_wave_selected(True),
                ))
            if show_coral:
                map_widget.add(GeoJSON(data=CORAL, name="珊瑚生態監測點", point_style=marker_style("#2f9e62", 8)))
            solara.display(map_widget)
        with solara.Div(classes=["panel-card", "map-info"]):
            solara.Markdown("### 景點資訊")
            options = [{"title": feature["properties"]["name"], "value": feature["properties"]["id"]} for feature in ATTRACTIONS["features"]]
            solara.Select(label="選擇景點", value=selected_id, values=options, on_value=set_selected_id)
            description = props.get("description") or "未提供"
            solara.Markdown(f"**景點名稱：** {props.get('name') or '未提供'}  \n**類型：** {props.get('category') or '未提供'}  \n**經度：** {props.get('longitude', '未提供')}  \n**緯度：** {props.get('latitude', '未提供')}  \n**座標用途：** {props.get('location_type') or '未提供'}  \n**資料更新：** {props.get('source_updated_at') or '未提供'}  \n**簡介：** {description[:180]}{'…' if len(description) > 180 else ''}  \n**資料來源：** [交通部觀光署]({props.get('source')})")
            if len(description) > 180:
                with solara.Details("閱讀完整景點介紹"):
                    solara.Markdown(description)
            buoy = STATIONS["features"][0]["properties"]
            solara.Markdown(f"### 浮標\n**{buoy['name']}（{buoy['station_code']}）**｜{buoy['longitude']}, {buoy['latitude']}  \n[中央氣象署資料來源]({buoy['source']})")
            wave_info = (wave_snapshot.get("data") or {}).get("liuqiu_monitoring")
            solara.Markdown("### 長浪監測點")
            if wave_selected and wave_info:
                raw_status = escape(wave_info.get("raw_status_text") or "原始狀態未提供")
                height = wave_info.get("maximum_significant_wave_height_m")
                period = wave_info.get("period_s")
                wave_period_label = escape(wave_info.get("monitoring_period_text") or "")
                height_label = f"{wave_period_label}最大示性浪高" if wave_period_label else "最大示性浪高"
                solara.Markdown(
                    f"**{escape(wave_info.get('name') or '未提供')}**  \n"
                    f"TDX 座標：{wave_info.get('longitude')}, {wave_info.get('latitude')}  \n"
                    f"原始狀態：{raw_status}  \n"
                    f"{height_label}：{'暫無資料' if height is None else f'{height:g} m'}  \n"
                    f"週期：{'暫無資料' if period is None else f'{period:g} s'}  \n"
                    f"原始更新時間：{escape(wave_info.get('raw_update_time') or '未提供')}"
                )
            elif wave_info:
                solara.Markdown("長浪資料已載入；點擊地圖上的藍色監測點查看資訊。")
            else:
                solara.Markdown(f"{escape(wave_status(wave_snapshot))}。")
            solara.Markdown(
                "站碼 46714D 來自 CWA 站表，不是 TDX KML 原始屬性。兩點以名稱及位置對照；"
                + (f"TDX 與 CWA 點位約相距 {wave_info['distance_to_cwa_m']:.1f} m，地圖縮放時圖示可能重疊。" if wave_info and wave_info.get("distance_to_cwa_m") is not None else "兩筆點位可能接近或重疊。")
                + "藍色小圓為原始 TDX 座標，橘色點為 CWA 座標，未移動任一點位。"
            )
            solara.Markdown("### 圖例與來源\n🔵 海岸遊憩景點　🟠 CWA 海象浮標　🟣 TDX 長浪監測（較小白框點）　🟢 珊瑚監測點  \n景點：交通部觀光署｜浮標：中央氣象署｜長浪：TDX/CWA｜珊瑚：海洋保育署｜底圖：內政部國土測繪中心。海象觀測不代表岸際狀況，不構成下水安全判斷。")


@solara.component
def TideTab(snapshot, set_snapshot):
    data = snapshot.get("data") or {}
    if snapshot.get("stale"):
        solara.Warning(f"潮汐資料已過期；顯示最後成功資料。{snapshot.get('last_error') or ''}")
    elif snapshot.get("data"):
        solara.Info(f"資料取得時間：{event_time(snapshot.get('last_successful_fetch_at'))}")
    else:
        solara.Warning("目前無法取得琉球鄉潮汐預報。" + (f"原因：{snapshot.get('last_error')}" if snapshot.get("last_error") else ""))
    future = upcoming_events(data)
    high, low = future["next_high"], future["next_low"]
    solara.Markdown("### 屏東縣琉球鄉潮汐預報")
    solara.Markdown(
        "<div class='summary-grid'>"
        f"<div class='summary-card high-tide'>下一次滿潮<strong>{event_time(high.get('datetime')) if high else '暫無資料'}</strong>{event_height(high)}</div>"
        f"<div class='summary-card low-tide'>下一次乾潮<strong>{event_time(low.get('datetime')) if low else '暫無資料'}</strong>{event_height(low)}</div>"
        "</div>"
    )
    solara.Markdown("#### 未來 48 小時滿乾潮事件（僅繪製官方事件點，非逐時潮高）")
    with solara.Div(classes=["chart-wrap"]):
        solara.Markdown(tide_chart_svg(future["events_48h"]))
    rows = ["<div class='table-wrap'><table class='event-table'><thead><tr><th>臺灣時間</th><th>事件</th><th>潮高（cm）</th></tr></thead><tbody>"]
    for event in future["events_48h"]:
        color = "#1687d9" if event["tide"] == "滿潮" else "#e07829"
        rows.append(f"<tr><td>{escape(event_time(event['datetime']))}</td><td><span style='color:{color};font-weight:700'>{escape(event['tide'])}</span></td><td>{escape(event_height(event))}</td></tr>")
    if not future["events_48h"]:
        rows.append("<tr><td colspan='3'>未來 48 小時沒有可顯示事件。</td></tr>")
    rows.append("</tbody></table></div>")
    solara.Markdown("#### 滿乾潮預報事件表")
    solara.Markdown("".join(rows))
    solara.Button("更新潮汐預報", on_click=lambda: set_snapshot(get_tide_data(force_refresh=True)), color="primary")
    solara.Markdown(f"資料來源：中央氣象署 F-A0021-001｜預報地點：{data.get('location_name', '屏東縣琉球鄉')}（LocationId {data.get('location_id', '10013220')}）｜潮高欄位 AboveLocalMSL（相對當地平均海平面，cm）｜API 呼叫 {snapshot.get('counts', {}).get('attempts', 0)} 次。")


@solara.component
def WaveWatchTab(snapshot, set_snapshot):
    data = snapshot.get("data") or {}
    monitoring = data.get("liuqiu_monitoring") or {}
    if snapshot.get("stale"):
        solara.Warning("長浪資料已過期；目前顯示最後一次成功取得的資料。" + (f"錯誤：{snapshot['last_error']}" if snapshot.get("last_error") else ""))
    elif not data:
        if "尚未設定" in (snapshot.get("last_error") or ""):
            solara.Info("尚未設定 TDX 憑證或 Wave Watch 網址；此狀態不會影響中央氣象署海象與潮汐資料。")
        else:
            solara.Warning("目前沒有可用的長浪監測資料；這不代表沒有警示或安全。")
    elif not monitoring:
        solara.Warning("回應中未匹配到小琉球監測點；這不代表沒有警示。")
    else:
        solara.Info(f"資料狀態：{escape(wave_status(snapshot))}｜API 最後成功擷取：{event_time(snapshot.get('last_successful_fetch_at'))}")

    solara.Markdown("### 小琉球長浪監測")
    if monitoring:
        period_label = monitoring.get("monitoring_period_text")
        height_label = f"{period_label}最大示性浪高" if period_label else "最大示性浪高"
        rows = [
            ("監測點", escape(monitoring.get("name") or "未提供")),
            ("官方原始狀態文字", escape(monitoring.get("raw_status_text") or "原始狀態未提供")),
            ("監測期間原文", escape(monitoring.get("monitoring_period_text") or "未提供")),
            (height_label, "暫無資料" if monitoring.get("maximum_significant_wave_height_m") is None else f"{monitoring['maximum_significant_wave_height_m']:g} m"),
            ("週期", "暫無資料" if monitoring.get("period_s") is None else f"{monitoring['period_s']:g} s"),
            ("TDX KML 座標（經度、緯度）", f"{monitoring.get('longitude')}, {monitoring.get('latitude')}"),
            ("CWA 對照站碼", escape(monitoring.get("station_code") or "未能對照")),
            ("原始監測更新時間（保留原文）", escape(monitoring.get("raw_update_time") or "未提供")),
            ("API 最後成功擷取時間", event_time(snapshot.get("last_successful_fetch_at"))),
        ]
        rows_html = "<div class='table-wrap'><table class='event-table'><tbody>" + "".join(
            f"<tr><th>{escape(label)}</th><td>{value}</td></tr>" for label, value in rows
        ) + "</tbody></table></div>"
        solara.Markdown(rows_html)
    else:
        solara.Markdown("小琉球資料尚未取得；各項監測值與狀態均不以其他測站或快照補值。")

    solara.Button("更新長浪監測", on_click=lambda: set_snapshot(get_wave_watch_data(force_refresh=True)), color="primary")
    attempts = snapshot.get("counts", {}).get("api_request_attempts", 0)
    solara.Markdown(
        f"資料來源：[TDX CWA 長浪監測 API]({WAVE_WATCH_API_URL})｜API 請求 {attempts} 次｜"
        f"目前快取 TTL {snapshot.get('ttl_seconds', 3600)} 秒（專案設計決策；TDX 未公布此服務更新頻率）。  \n"
        "TDX KML 沒有結構化站碼、WarningStatus、StartTime/EndTime 欄位；頁面呈現 KML 描述原文解析出的文字和值。"
        "原始更新時間沒有完整年份與時區，因此照原文顯示。資料為浮標監測，不代表岸際狀況，也不可單獨作為下水安全判斷。"
    )


@solara.component
def SpatialAnalysisTab(selected_id, set_selected_id, show_buffers, set_show_buffers,
                       show_distance_line, set_show_distance_line):
    rows = SPATIAL_ANALYSIS["rows"]
    selected = next((row for row in rows if row["id"] == selected_id), rows[0])
    selected_feature = ATTRACTION_BY_ID[selected["id"]]
    summary = SPATIAL_ANALYSIS["summary"]
    options = [{"title": row["name"], "value": row["id"]} for row in rows]
    map_widget = create_map(selected_feature)

    if show_buffers:
        buffer_colors = {1000: "#2f9e62", 2000: "#d68a00", 3000: "#744fc6"}
        for feature in SPATIAL_ANALYSIS["buffers"]["features"]:
            radius = feature["properties"]["radius_m"]
            color = buffer_colors[radius]
            map_widget.add(GeoJSON(
                data={"type": "FeatureCollection", "features": [feature]},
                name=f"浮標 {radius // 1000} 公里累積環域",
                style={"color": color, "weight": 2, "fillColor": color, "fillOpacity": 0.09},
            ))
    if show_distance_line:
        line_feature = next(feature for feature in SPATIAL_ANALYSIS["distance_lines"]["features"]
                            if feature["properties"]["id"] == selected["id"])
        map_widget.add(GeoJSON(
            data={"type": "FeatureCollection", "features": [line_feature]},
            name=f"{selected['name']}至浮標直線",
            style={"color": "#d23b76", "weight": 3, "dashArray": "6,5"},
        ))

    def select_map_feature(**kwargs):
        clicked_id = (kwargs.get("feature") or {}).get("properties", {}).get("id")
        if clicked_id in ATTRACTION_BY_ID:
            set_selected_id(clicked_id)

    map_widget.add(GeoJSON(
        data=ATTRACTIONS,
        name="海岸遊憩景點",
        point_style=marker_style("#1687d9", 9),
        on_click=select_map_feature,
    ))
    map_widget.add(GeoJSON(data=STATIONS, name="CWA 小琉球浮標 46714D", point_style=marker_style("#f28c28", 11)))

    with solara.Div(classes=["spatial-layout"]):
        with solara.Div(classes=["panel-card", "spatial-map-panel"]):
            solara.Markdown("### 景點與小琉球浮標空間關係")
            with solara.Div(classes=["layer-controls"]):
                solara.Checkbox(label="顯示 1／2／3 公里累積環域", value=show_buffers, on_value=set_show_buffers)
                solara.Checkbox(label="顯示所選景點至浮標連線", value=show_distance_line, on_value=set_show_distance_line)
            solara.display(map_widget)
            solara.Markdown(
                "**環域顏色：** 綠 1 km、橘 2 km、紫 3 km；皆為由浮標向外累積的 Buffer。"
                "距離尺度是研究設定，不是官方監測或安全範圍。"
            )
        with solara.Div(classes=["panel-card", "spatial-info-panel"]):
            solara.Markdown("### 距離分析")
            solara.Select(label="選擇景點", value=selected_id, values=options, on_value=set_selected_id)
            solara.Markdown(
                "<div class='summary-grid spatial-summary'>"
                f"<div class='summary-card'>景點數<strong>{summary['attraction_count']}</strong></div>"
                f"<div class='summary-card'>最近<strong>{summary['minimum_distance_m']:.1f} m</strong></div>"
                f"<div class='summary-card'>平均<strong>{summary['mean_distance_m']:.1f} m</strong></div>"
                f"<div class='summary-card'>最遠<strong>{summary['maximum_distance_m']:.1f} m</strong></div>"
                f"<div class='summary-card'>位於 1 km 內<strong>{summary['within_1km_count']}</strong></div>"
                f"<div class='summary-card'>位於 2 km 內<strong>{summary['within_2km_count']}</strong></div>"
                f"<div class='summary-card'>位於 3 km 內<strong>{summary['within_3km_count']}</strong></div>"
                "</div>"
            )
            solara.Markdown(
                f"**所選景點：** {escape(selected['name'])}  \n"
                f"**距離浮標：** {selected['distance_m']:.2f} m（{selected['distance_km']:.3f} km）  \n"
                f"**累積環域：** 1 km {'是' if selected['within_1km'] else '否'}、"
                f"2 km {'是' if selected['within_2km'] else '否'}、3 km {'是' if selected['within_3km'] else '否'}  \n"
                f"**互斥距離組：** {escape(selected['exclusive_band'])}"
            )
            table = ["<div class='table-wrap'><table class='event-table distance-table'><thead><tr><th>景點（由近至遠）</th><th>公尺</th><th>公里</th><th>≤1 km</th><th>≤2 km</th><th>≤3 km</th></tr></thead><tbody>"]
            for row in rows:
                name = escape(row["name"])
                selected_mark = " class='selected-distance-row'" if row["id"] == selected_id else ""
                table.append(
                    f"<tr{selected_mark}><td>{name}</td><td>{row['distance_m']:.2f}</td><td>{row['distance_km']:.3f}</td>"
                    f"<td>{'是' if row['within_1km'] else '否'}</td><td>{'是' if row['within_2km'] else '否'}</td>"
                    f"<td>{'是' if row['within_3km'] else '否'}</td></tr>"
                )
            table.append("</tbody></table></div>")
            solara.Markdown("".join(table))
            band_counts = summary["exclusive_band_counts"]
            solara.Markdown(
                "**互斥距離組筆數：** "
                f"0–1 km：{band_counts['0–1 km（含 1 km 邊界）']}；"
                f">1–2 km：{band_counts['>1–2 km（含 2 km 邊界）']}；"
                f">2–3 km：{band_counts['>2–3 km（含 3 km 邊界）']}；"
                f">3 km：{band_counts['>3 km']}。"
            )
            solara.Markdown(
                "### 方法與限制\n"
                f"來源 CRS：{SPATIAL_ANALYSIS['source_crs']}（RFC 7946 GeoJSON WGS 84）；"
                f"分析 CRS：{SPATIAL_ANALYSIS['analysis_crs']}（TWD97 / TM2 zone 121，單位公尺）。  \n"
                "距離為投影平面上景點 Point 至浮標 Point 的直線距離，不是航線、步行距離或海上可通行距離。"
                "環域以高解析度圓形 Buffer 表示，使用 covers 判斷，邊界點納入。累積環域的 2 km 包含 1 km 內點，"
                "3 km 包含 2 km 內點；互斥組則分為 0–1、>1–2、>2–3、>3 km。  \n"
                f"景點來源：[交通部觀光署]({escape(SPATIAL_ANALYSIS['source_urls']['attractions'][0])})；"
                f"浮標來源：[中央氣象署]({escape(SPATIAL_ANALYSIS['source_urls']['station'])})。"
                "距離遠近不代表海岸遊憩安全程度。"
            )


@solara.component
def Page():
    selected_id, set_selected_id = solara.use_state(ATTRACTION_IDS[0])
    show_attractions, set_show_attractions = solara.use_state(True)
    show_station, set_show_station = solara.use_state(True)
    show_coral, set_show_coral = solara.use_state(False)
    show_wave_watch, set_show_wave_watch = solara.use_state(True)
    wave_selected, set_wave_selected = solara.use_state(False)
    spatial_selected_id, set_spatial_selected_id = solara.use_state(SPATIAL_ANALYSIS["rows"][0]["id"])
    show_spatial_buffers, set_show_spatial_buffers = solara.use_state(True)
    show_spatial_line, set_show_spatial_line = solara.use_state(True)
    active_tab, set_active_tab = solara.use_state(0)
    # 三個服務分別取得程序共用快取；切換頁籤或景點不會重取資料。
    initial_marine = solara.use_memo(get_marine_data, [])
    marine_snapshot, set_marine_snapshot = solara.use_state(initial_marine)
    initial_tide = solara.use_memo(get_tide_data, [])
    tide_snapshot, set_tide_snapshot = solara.use_state(initial_tide)
    initial_wave = solara.use_memo(get_wave_watch_data, [])
    wave_snapshot, set_wave_snapshot = solara.use_state(initial_wave)

    solara.Title("小琉球海象與海岸遊憩安全監控平台")
    solara.Style("""
    html, body, #root, #solara-main { width:100%; max-width:100%; }
    *, *::before, *::after { box-sizing:border-box; }
    .site-shell { width:100%; max-width:1440px; margin:0 auto; padding:16px; min-width:0; }
    .site-header { background:#073b5c; color:#fff; border-radius:14px; padding:20px 24px; margin-bottom:14px; }
    .site-header h1 { color:#fff; margin:0 0 4px; font-size:clamp(1.35rem,2.4vw,2rem); line-height:1.25; }
    .site-header p { color:#c7e7f5; margin:0; }
    .page-navigation { display:flex; flex-wrap:wrap; gap:8px; width:100%; margin:0 0 14px; padding:10px; background:#eaf5fa; border-radius:12px; }
    .page-navigation .v-btn { min-width:0; }
    .page-content { display:block; width:100%; max-width:100%; min-width:0; }
    .marine-weather-grid { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:10px; margin:10px 0 16px; }
    .weather-card,.summary-card { min-width:0; background:#f0f8fc; border:1px solid #d5eaf3; border-radius:11px; padding:12px; }
    .weather-card { display:flex; flex-direction:column; gap:6px; }
    .weather-card small { color:#526c7a; font-size:.84rem; }
    .weather-card strong,.summary-card strong { color:#073b5c; font-size:1.08rem; overflow-wrap:anywhere; }
    .summary-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:10px; margin:10px 0 16px; }
    .summary-card strong { display:block; margin:5px 0 2px; }
    .high-tide { border-left:5px solid #1687d9; }
    .low-tide { border-left:5px solid #e07829; }
    .map-layout { display:grid; grid-template-columns:minmax(0,1.85fr) minmax(280px,1fr); gap:14px; align-items:start; min-width:0; }
    .panel-card { min-width:0; border:1px solid #d8e8ef; border-radius:12px; padding:14px; background:#fff; }
    .map-panel { min-width:0; }
    .layer-controls { display:flex; flex-wrap:wrap; gap:2px 14px; align-items:center; }
    .layer-controls .v-input { margin:0!important; padding:0!important; min-width:0; }
    .layer-controls .v-selection-control { min-height:34px!important; }
    .map-panel .jupyter-widgets,.map-panel .widget-subarea,.map-panel .leaflet-container { width:100%!important; min-width:0!important; max-width:100%!important; }
    .map-panel .jupyter-widgets { flex:1 1 0!important; }
    .chart-wrap,.table-wrap { width:100%; min-width:0; }
    .tide-chart { display:block; width:100%; height:auto; }
    .tide-chart-empty { padding:18px; color:#526c7a; background:#f7fafc; border-radius:8px; }
    .event-table { width:100%; border-collapse:collapse; margin:8px 0; font-size:.94rem; }
    .event-table th,.event-table td { border-bottom:1px solid #d8e8ef; text-align:left; padding:8px 6px; }
    .wave-summary-card { margin:8px 0; padding:13px; border:1px solid #c9dce8; border-left:5px solid #1463c5; border-radius:10px; background:#f2f8fc; }
    .wave-summary-card strong { color:#073b5c; }
    .spatial-layout { display:grid; grid-template-columns:minmax(0,1.45fr) minmax(360px,1fr); gap:14px; align-items:start; min-width:0; }
    .spatial-map-panel,.spatial-info-panel { min-width:0; }
    .spatial-summary { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .distance-table { width:100%; table-layout:fixed; font-size:.78rem; overflow-wrap:anywhere; }
    .distance-table th,.distance-table td { padding:6px 4px; word-break:break-all; }
    .selected-distance-row { background:#edf7fc; font-weight:700; }
    @media(max-width:1050px) { .spatial-layout { grid-template-columns:minmax(0,1fr); } }
    @media(max-width:1050px) { .marine-weather-grid { grid-template-columns:repeat(3,minmax(0,1fr)); } }
    @media(max-width:760px) { .site-shell { padding:9px; } .site-header { padding:16px; } .map-layout { display:flex; flex-direction:column; gap:10px; } .panel-card,.map-panel,.map-info,.spatial-map-panel,.spatial-info-panel { width:100%; } .marine-weather-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:7px; } .weather-card,.summary-card { padding:10px; } .summary-grid { grid-template-columns:1fr; } .map-panel .leaflet-container,.spatial-map-panel .leaflet-container { height:480px!important; } .event-table { font-size:.76rem; } }
    """)
    with solara.Div(classes=["site-shell"]):
        with solara.Div(classes=["site-header"]):
            solara.Markdown("<h1>小琉球海象與海岸遊憩安全監控平台</h1><p>Liuqiu Marine Monitoring</p>")
        # 導覽按鈕與頁面內容分屬不同容器，避免內容被放進 Vuetify Tabs 標頭列。
        with solara.Div(classes=["page-navigation"]):
            solara.Button("即時監測", on_click=lambda: set_active_tab(0), color="#073b5c" if active_tab == 0 else None, outlined=active_tab != 0)
            solara.Button("海岸遊憩地圖", on_click=lambda: set_active_tab(1), color="#073b5c" if active_tab == 1 else None, outlined=active_tab != 1)
            solara.Button("潮汐預報", on_click=lambda: set_active_tab(2), color="#073b5c" if active_tab == 2 else None, outlined=active_tab != 2)
            solara.Button("長浪監測", on_click=lambda: set_active_tab(3), color="#073b5c" if active_tab == 3 else None, outlined=active_tab != 3)
            solara.Button("空間分析", on_click=lambda: set_active_tab(4), color="#073b5c" if active_tab == 4 else None, outlined=active_tab != 4)
        with solara.Div(classes=["page-content"]):
            if active_tab == 0:
                MarineTab(marine_snapshot, tide_snapshot, set_marine_snapshot,
                          wave_snapshot, lambda: set_active_tab(3))
            elif active_tab == 1:
                MapTab(selected_id, set_selected_id, show_attractions, set_show_attractions,
                       show_station, set_show_station, show_coral, set_show_coral,
                       show_wave_watch, set_show_wave_watch, wave_snapshot,
                       wave_selected, set_wave_selected)
            elif active_tab == 2:
                TideTab(tide_snapshot, set_tide_snapshot)
            elif active_tab == 3:
                WaveWatchTab(wave_snapshot, set_wave_snapshot)
            else:
                SpatialAnalysisTab(spatial_selected_id, set_spatial_selected_id,
                                   show_spatial_buffers, set_show_spatial_buffers,
                                   show_spatial_line, set_show_spatial_line)
