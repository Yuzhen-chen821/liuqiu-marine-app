"""小琉球海象與海岸遊憩安全監控平台。"""
import json
from datetime import datetime, timedelta
from html import escape
from pathlib import Path
from zoneinfo import ZoneInfo

import solara
from ipyleaflet import DrawControl, FullScreenControl, GeoJSON, LayersControl, ScaleControl, TileLayer, WidgetControl
from leafmap.leafmap import Map as LeafmapMap
from services.marine_api import TTL_SECONDS as MARINE_CACHE_TTL_SECONDS
from services.tide_api import upcoming_events
from services.wave_watch_api import API_URL_DEFAULT as WAVE_WATCH_API_URL
from services.spatial_analysis import analyze_spatial_data
from services import wave_orientation
from services.marine_history_ui import HistoryTab
from services.data_mode import (
    LIVE_MODE,
    SNAPSHOT_MODE,
    default_mode,
    get_bundle,
    get_dataset,
    get_page_bundle,
    has_invalid_environment_mode,
)
from services.map_interaction import (
    SELECTION_PROMPT,
    bind_geojson_click,
    clear_selection,
    format_data_value,
    log_info_panel_update,
    log_map_layer_state,
    select_attraction,
    select_feature,
    selected_feature_key,
)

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


def snapshot_capture_display(snapshot):
    """顯示來源擷取時間；沒有 manifest 時把檔案 mtime 明確標成非擷取時間。"""
    retrieved_at = snapshot.get("snapshot_retrieved_at")
    if retrieved_at:
        return f"{event_time(retrieved_at)}（部署 manifest retrieved_at）"
    modified_at = snapshot.get("snapshot_file_modified_at")
    if modified_at:
        return f"未提供（檔案修改時間 {event_time(modified_at)}；不是來源擷取時間）"
    return "未提供"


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


def tide_chart_svg(events, now=None, *, mobile=False):
    """繪製未來 48 小時實際事件點，每 6 小時刻度並顯示零潮高基準線。"""
    if not events:
        return "<div class='tide-chart-empty'>未來 48 小時沒有可顯示的預報事件。</div>"
    tz = ZoneInfo("Asia/Taipei")
    now = (now or datetime.now(tz)).astimezone(tz)
    end = now + timedelta(hours=48)
    width, height = (420, 285) if mobile else (960, 300)
    left, right, top, bottom = (66, 14, 20, 58) if mobile else (86, 24, 24, 64)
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
    axis_label = "潮高（cm）" if mobile else "潮高（cm，相對當地平均海平面）"
    parts.append(f"<text x='16' y='{top + plot_height/2:.1f}' transform='rotate(-90 16 {top + plot_height/2:.1f})' text-anchor='middle' font-size='12' fill='#526c7a'>{axis_label}</text>")
    tick_step = 12 if mobile else 6
    for tick in range(0, 49, tick_step):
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


def create_map(feature=None, *, center=None, zoom=None):
    base = TileLayer(url=BASEMAP_URL, name="國土測繪中心通用電子地圖", attribution=BASEMAP_ATTRIBUTION)
    props = (feature or {}).get("properties", {})
    map_widget = LeafmapMap(
        center=center or ((props["latitude"], props["longitude"]) if props else (22.345, 120.378)),
        zoom=zoom if zoom is not None else 14,
        basemap=base,
    )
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


def sync_map_overlays(map_widget, overlays):
    """Replace only overlays on a session-owned map widget, keeping its viewport."""
    for layer in list(map_widget.layers)[1:]:
        map_widget.remove_layer(layer)
    for layer in overlays:
        map_widget.add(layer)


def selected_feature_from_layers(selected_key, layer_sets):
    if not selected_key:
        return None
    for kind, collection in layer_sets:
        for feature in collection.get("features", []):
            if selected_feature_key(kind, feature) == selected_key:
                return kind, feature
    return None


def selected_marker(feature, on_click):
    layer = GeoJSON(
        data={"type": "FeatureCollection", "features": [feature]},
        name="目前選取點位（高亮）",
        point_style={"color": "#263238", "fillColor": "#ffd166", "fillOpacity": 1, "weight": 4, "radius": 15},
    )
    return bind_geojson_click(layer, on_click)


@solara.component
def MarineTab(snapshot, tide_snapshot, refresh_marine, wave_snapshot, navigate_wave, data_mode):
    data = snapshot.get("data") or {}
    tide_data = tide_snapshot.get("data") or {}
    next_tides = upcoming_events(tide_data)
    high, low = next_tides["next_high"], next_tides["next_low"]
    if snapshot.get("stale"):
        solara.Warning(f"海象資料已過期；浮標觀測時間：{event_time(data.get('observed_at'))}；{snapshot.get('last_error') or ''}")
    elif snapshot.get("data") and data_mode == SNAPSHOT_MODE:
        solara.Info(f"快照模式｜浮標原始觀測時間：{event_time(data.get('observed_at'))}｜非即時資料")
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
    solara.Button("重新載入海象快照" if data_mode == SNAPSHOT_MODE else "更新即時海象",
                  on_click=refresh_marine, color="primary")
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
def MapTab(selected_key, set_selected_key, show_attractions, set_show_attractions,
           show_station, set_show_station, show_coral, set_show_coral,
           show_wave_watch, set_show_wave_watch, wave_snapshot, marine_snapshot):
    map_widget = solara.use_memo(lambda: create_map(center=(22.345, 120.378), zoom=12), [])
    wave_geojson = wave_feature_collection(wave_snapshot)

    def click_handler(kind):
        def handle_click(event, feature, **metadata):
            select_feature(feature, kind, set_selected_key, source=f"map:{kind}")
        return handle_click

    overlays = []
    if show_attractions:
        overlays.append(bind_geojson_click(
            GeoJSON(data=ATTRACTIONS, name="海岸遊憩景點", point_style=marker_style("#1687d9", 9)),
            click_handler("attraction"),
        ))
    if show_station:
        overlays.append(bind_geojson_click(
            GeoJSON(data=STATIONS, name="CWA 海象浮標", point_style=marker_style("#f28c28", 11)),
            click_handler("station"),
        ))
    if show_wave_watch and wave_geojson["features"]:
        overlays.append(bind_geojson_click(
            GeoJSON(data=wave_geojson, name="TDX 長浪監測", point_style={"color": "#ffffff", "fillColor": "#6f42c1", "fillOpacity": 1, "weight": 2, "radius": 8}),
            click_handler("wave_watch"),
        ))
    if show_coral:
        overlays.append(bind_geojson_click(
            GeoJSON(data=CORAL, name="珊瑚生態監測點", point_style=marker_style("#2f9e62", 8)),
            click_handler("coral"),
        ))

    layer_sets = [("attraction", ATTRACTIONS), ("station", STATIONS), ("wave_watch", wave_geojson), ("coral", CORAL)]
    selected = selected_feature_from_layers(selected_key, layer_sets)
    log_info_panel_update("map", selected_key, selected is not None)
    visible_kind = {"attraction": show_attractions, "station": show_station, "wave_watch": show_wave_watch, "coral": show_coral}
    if selected and visible_kind[selected[0]]:
        overlays.append(selected_marker(selected[1], click_handler(selected[0])))
    sync_map_overlays(map_widget, overlays)
    log_map_layer_state("coastal_map", map_widget)

    with solara.Div(classes=["map-layout"]):
        with solara.Div(classes=["panel-card", "map-panel"]):
            solara.Markdown("### 小琉球互動地圖")
            with solara.Div(classes=["layer-controls"]):
                solara.Checkbox(label=f"海岸景點（{len(ATTRACTIONS['features'])}）", value=show_attractions, on_value=set_show_attractions)
                solara.Checkbox(label=f"海象浮標（{len(STATIONS['features'])}）", value=show_station, on_value=set_show_station)
                solara.Checkbox(label=f"珊瑚監測（{len(CORAL['features'])}）", value=show_coral, on_value=set_show_coral)
                solara.Checkbox(label=f"長浪監測（{len(wave_geojson['features'])}）", value=show_wave_watch, on_value=set_show_wave_watch)
            solara.display(map_widget)
        with solara.Div(classes=["panel-card", "map-info"]):
            solara.Markdown("### 點位資訊")
            attraction_options = [{"title": "未選取景點", "value": ""}] + [
                {"title": feature["properties"]["name"], "value": feature["properties"]["id"]}
                for feature in ATTRACTIONS["features"]
            ]
            selected_attraction_id = selected_key.split(":", 1)[1] if selected_key and selected_key.startswith("attraction:") else ""
            def select_from_map_dropdown(value):
                select_attraction(value or None, set_selected_key, source="map_dropdown")
            solara.Select(label="選擇景點", value=selected_attraction_id, values=attraction_options,
                          on_value=select_from_map_dropdown)
            solara.Button("清除選取", on_click=lambda: clear_selection(set_selected_key), outlined=True, disabled=selected_key is None)
            solara.Markdown("### 重疊監測點選擇")
            solara.Markdown("浮標及長浪監測點位置接近；可用下列按鈕明確選擇資料來源，原始座標不變。")
            buoy_feature = STATIONS["features"][0]
            solara.Button("查看 CWA 海象浮標", on_click=lambda: select_feature(buoy_feature, "station", set_selected_key), disabled=not show_station)
            wave_info = (wave_snapshot.get("data") or {}).get("liuqiu_monitoring")
            wave_feature = wave_geojson["features"][0] if wave_geojson["features"] else None
            if wave_feature:
                solara.Button("查看 TDX 長浪監測", on_click=lambda: select_feature(wave_feature, "wave_watch", set_selected_key), disabled=not show_wave_watch)

            if selected is None:
                solara.Markdown(SELECTION_PROMPT)
            else:
                kind, feature = selected
                props = feature.get("properties") or {}
                if kind == "attraction":
                    description = props.get("description") or "暫無資料"
                    solara.Markdown(
                        f"**景點：** {escape(str(props.get('name') or '暫無資料'))}  \n"
                        f"**類型：** {escape(str(props.get('category') or '暫無資料'))}  \n"
                        f"**座標：** {format_data_value(props.get('longitude'))}, {format_data_value(props.get('latitude'))}  \n"
                        f"**座標用途：** {escape(str(props.get('location_type') or '暫無資料'))}  \n"
                        f"**資料更新：** {escape(str(props.get('source_updated_at') or '暫無資料'))}  \n"
                        f"**簡介：** {escape(str(description))}  \n**來源：** [{escape(str(props.get('source') or '來源未提供'))}]({props.get('source') or '#'})"
                    )
                elif kind == "station":
                    data = marine_snapshot.get("data") or {}
                    solara.Markdown(
                        f"**CWA 浮標：** {escape(str(props.get('name') or '暫無資料'))}（{escape(str(props.get('station_code') or '站碼未提供'))}）  \n"
                        f"**座標：** {format_data_value(props.get('longitude'))}, {format_data_value(props.get('latitude'))}  \n"
                        f"**觀測時間：** {escape(event_time(data.get('observed_at')) if data.get('observed_at') else '暫無資料')}  \n"
                        f"**浪高：** {show_value(data.get('wave_height_m'), ' m')}；**週期：** {show_value(data.get('wave_period_s'), ' s')}；**波向：** {show_value(data.get('wave_direction_deg'), '°')}  \n"
                        f"**風速：** {show_value(data.get('wind_speed_ms'), ' m/s')}；**風向：** {show_value(data.get('wind_direction_deg'), '°')}；**海溫：** {show_value(data.get('sea_temperature_c'), ' °C')}  \n"
                        f"**來源：** [中央氣象署]({props.get('source') or '#'})"
                    )
                elif kind == "wave_watch":
                    details = wave_info or {}
                    solara.Markdown(
                        f"**TDX 長浪監測：** {escape(str(details.get('name') or props.get('name') or '暫無資料'))}  \n"
                        f"**原始狀態：** {escape(str(details.get('raw_status_text') or '暫無資料'))}  \n"
                        f"**最大示性浪高：** {show_value(details.get('maximum_significant_wave_height_m'), ' m')}；"
                        f"**週期：** {show_value(details.get('period_s'), ' s')}  \n"
                        f"**原始更新時間：** {escape(str(details.get('raw_update_time') or '暫無資料'))}  \n"
                        f"**來源：** [{WAVE_WATCH_API_URL}]({WAVE_WATCH_API_URL})"
                    )
                else:
                    solara.Markdown(
                        f"**珊瑚監測點：** {escape(str(props.get('name') or '暫無資料'))}  \n"
                        f"**類型：** {escape(str(props.get('category') or '暫無資料'))}  \n"
                        f"**座標：** {format_data_value(props.get('longitude'))}, {format_data_value(props.get('latitude'))}  \n"
                        f"**調查資料：** {escape(str(props.get('survey') or props.get('description') or '暫無資料'))}  \n"
                        f"**來源：** [{escape(str(props.get('source_name') or '海洋保育署資料'))}]({props.get('source') or '#'})"
                    )
            solara.Markdown("景點／監測值只呈現既有來源資料；缺值顯示暫無資料。浮標資料不代表岸際狀況，也不構成安全判斷。")


@solara.component
def TideTab(snapshot, refresh_tide, data_mode):
    data = snapshot.get("data") or {}
    if snapshot.get("stale"):
        solara.Warning(f"潮汐資料已過期；顯示最後成功資料。{snapshot.get('last_error') or ''}")
    elif snapshot.get("data") and data_mode == SNAPSHOT_MODE:
        data_range = snapshot["data"].get("events") or []
        first = data_range[0].get("datetime") if data_range else None
        last = data_range[-1].get("datetime") if data_range else None
        solara.Info(f"快照模式｜琉球鄉預報事件：{event_time(first)} 至 {event_time(last)}｜非即時資料")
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
        solara.Markdown(
            "<div class='chart-variants'>"
            f"<div class='chart-desktop'>{tide_chart_svg(future['events_48h'])}</div>"
            f"<div class='chart-mobile'>{tide_chart_svg(future['events_48h'], mobile=True)}</div>"
            "</div>"
        )
    rows = ["<div class='table-wrap'><table class='event-table'><thead><tr><th>臺灣時間</th><th>事件</th><th>潮高（cm）</th></tr></thead><tbody>"]
    for event in future["events_48h"]:
        color = "#1687d9" if event["tide"] == "滿潮" else "#e07829"
        rows.append(
            f"<tr><td data-label='臺灣時間'>{escape(event_time(event['datetime']))}</td>"
            f"<td data-label='事件'><span style='color:{color};font-weight:700'>{escape(event['tide'])}</span></td>"
            f"<td data-label='潮高（cm）'>{escape(event_height(event))}</td></tr>"
        )
    if not future["events_48h"]:
        rows.append("<tr><td colspan='3'>未來 48 小時沒有可顯示事件。</td></tr>")
    rows.append("</tbody></table></div>")
    solara.Markdown("#### 滿乾潮預報事件表")
    solara.Markdown("".join(rows))
    solara.Button("重新載入潮汐快照" if data_mode == SNAPSHOT_MODE else "更新潮汐預報",
                  on_click=refresh_tide, color="primary")
    solara.Markdown(f"資料來源：中央氣象署 F-A0021-001｜預報地點：{data.get('location_name', '屏東縣琉球鄉')}（LocationId {data.get('location_id', '10013220')}）｜潮高欄位 AboveLocalMSL（相對當地平均海平面，cm）｜API 呼叫 {snapshot.get('counts', {}).get('attempts', 0)} 次。")


@solara.component
def WaveWatchTab(snapshot, refresh_wave_watch, data_mode):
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
    elif data_mode == SNAPSHOT_MODE:
        solara.Info(f"快照模式｜原始監測更新時間：{escape(monitoring.get('raw_update_time') or '未提供')}｜非即時資料")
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
        ]
        if data_mode == SNAPSHOT_MODE:
            rows.extend([
                ("來源擷取時間", snapshot_capture_display(snapshot)),
                ("檔案修改時間（非來源擷取時間）", event_time(snapshot.get("snapshot_file_modified_at"))),
            ])
        else:
            rows.append(("API 最後成功擷取時間", event_time(snapshot.get("last_successful_fetch_at"))))
        rows_html = "<div class='table-wrap'><table class='event-table key-value-table'><tbody>" + "".join(
            f"<tr><th>{escape(label)}</th><td>{value}</td></tr>" for label, value in rows
        ) + "</tbody></table></div>"
        solara.Markdown(rows_html)
    else:
        solara.Markdown("小琉球資料尚未取得；各項監測值與狀態均不以其他測站或快照補值。")

    solara.Button("重新載入長浪快照" if data_mode == SNAPSHOT_MODE else "更新長浪監測",
                  on_click=refresh_wave_watch, color="primary")
    attempts = snapshot.get("counts", {}).get("api_request_attempts", 0)
    solara.Markdown(
        f"資料來源：[TDX CWA 長浪監測 API]({WAVE_WATCH_API_URL})｜API 請求 {attempts} 次｜"
        f"目前快取 TTL {snapshot.get('ttl_seconds', 3600)} 秒（專案設計決策；TDX 未公布此服務更新頻率）。  \n"
        "TDX KML 沒有結構化站碼、WarningStatus、StartTime/EndTime 欄位；頁面呈現 KML 描述原文解析出的文字和值。"
        "原始更新時間沒有完整年份與時區，因此照原文顯示。資料為浮標監測，不代表岸際狀況，也不可單獨作為下水安全判斷。"
    )


@solara.component
def SpatialAnalysisTab(selected_key, set_selected_key, show_buffers, set_show_buffers,
                       show_distance_line, set_show_distance_line, marine_snapshot,
                       wave_mode, set_wave_mode, simulated_wave_direction, set_simulated_wave_direction,
                       coastal_scale, set_coastal_scale, show_coastal_orientation, set_show_coastal_orientation):
    rows = SPATIAL_ANALYSIS["rows"]
    selected_id = selected_key.split(":", 1)[1] if selected_key and selected_key.startswith("attraction:") else None
    selected = next((row for row in rows if row["id"] == selected_id), None)
    summary = SPATIAL_ANALYSIS["summary"]
    options = [{"title": "未選取景點", "value": ""}] + [{"title": row["name"], "value": row["id"]} for row in rows]
    map_widget = solara.use_memo(lambda: create_map(center=(22.32293, 120.37777), zoom=10), [])
    # Keep the same Leaflet widget instance, then synchronize its overlays as one stable set.
    overlays = []

    observation = wave_orientation.marine_snapshot_direction(
        marine_snapshot, ttl_seconds=MARINE_CACHE_TTL_SECONDS
    )
    is_simulation = wave_mode == "simulation"
    chosen_direction = (
        wave_orientation.normalize_bearing(simulated_wave_direction)
        if is_simulation else observation["direction_deg"]
    )
    direction_label = "自訂波向模擬" if is_simulation else "中央氣象署浮標波浪來向"
    direction_status = (
        "假設情境（非觀測資料；未呼叫 API）"
        if is_simulation else observation["status"]
    )
    direction_text = "暫無資料" if chosen_direction is None else f"{chosen_direction:.0f}°"
    orientation = wave_orientation.analyze_wave_orientation(chosen_direction, coastal_scale)
    coast_points, normal_lines = wave_orientation.coastal_orientation_feature_collections(orientation)

    if show_buffers:
        buffer_colors = {1000: "#2f9e62", 2000: "#d68a00", 3000: "#744fc6"}
        for feature in SPATIAL_ANALYSIS["buffers"]["features"]:
            radius = feature["properties"]["radius_m"]
            color = buffer_colors[radius]
            overlays.append(GeoJSON(
                data={"type": "FeatureCollection", "features": [feature]},
                name=f"浮標 {radius // 1000} 公里累積環域",
                style={"color": color, "weight": 2, "fillColor": color, "fillOpacity": 0.09, "interactive": False},
            ))

    if show_coastal_orientation:
        overlays.append(GeoJSON(
            data=wave_orientation.STATIC_ORIENTATION["land_geojson"],
            name="2019 琉球鄉行政區面代理",
            style={"color": "#647c61", "weight": 1, "fillColor": "#dce9df", "fillOpacity": 0.12, "interactive": False},
        ))
        overlays.append(GeoJSON(
            data=wave_orientation.STATIC_ORIENTATION["boundary_geojson"],
            name="行政區外環（代理岸線）",
            style={"color": "#155e75", "weight": 2.2, "interactive": False},
        ))

    if show_distance_line and selected:
        line_feature = next(
            feature for feature in SPATIAL_ANALYSIS["distance_lines"]["features"]
            if feature["properties"]["id"] == selected["id"]
        )
        overlays.append(GeoJSON(
            data={"type": "FeatureCollection", "features": [line_feature]},
            name=f"{selected['name']}至浮標距離（橘色點線）",
            style={"color": "#d68a00", "weight": 3, "dashArray": "2,7", "interactive": False},
        ))

    def select_spatial_attraction(event, feature, **metadata):
        select_feature(feature, "attraction", set_selected_key, source="map:spatial_attraction")

    def select_spatial_station(event, feature, **metadata):
        select_feature(feature, "station", set_selected_key, source="map:spatial_station")

    if show_coastal_orientation:
        overlays.append(GeoJSON(
            data=coast_points,
            name=f"最近代理岸線位置（{coastal_scale} m）",
            point_style={**marker_style("#008f68", 6), "interactive": False},
        ))
        overlays.append(GeoJSON(
            data=normal_lines,
            name=f"海岸向海法線（綠色實線，{coastal_scale} m）",
            style={"color": "#008f68", "weight": 5, "opacity": 1, "interactive": False},
        ))
        buoy = STATIONS["features"][0]["geometry"]["coordinates"]
        wave_arrow = wave_orientation.direction_feature_collection(
            buoy[0], buoy[1], chosen_direction,
            mode="simulation" if is_simulation else "observation",
        )
        if wave_arrow["features"]:
            wave_color = "#7041b8" if is_simulation else "#c51b8a"
            overlays.append(GeoJSON(
                data=wave_arrow,
                name=f"波浪來向 {direction_text}（指向波源）",
                style={"color": wave_color, "weight": 6, "opacity": 1, "dashArray": "8,6", "interactive": False},
            ))

    # Put selectable points after decorative geometry so their visible hit targets stay on top.
    overlays.append(bind_geojson_click(GeoJSON(
        data=ATTRACTIONS,
        name="海岸遊憩景點",
        point_style=marker_style("#1687d9", 9),
    ), select_spatial_attraction))
    overlays.append(bind_geojson_click(GeoJSON(
        data=STATIONS,
        name="CWA 小琉球浮標 46714D",
        point_style=marker_style("#f28c28", 11),
    ), select_spatial_station))

    selected_map_feature = selected_feature_from_layers(
        selected_key, [("attraction", ATTRACTIONS), ("station", STATIONS)]
    )
    log_info_panel_update("spatial_analysis", selected_key, selected_map_feature is not None)
    if selected_map_feature:
        selected_kind, selected_feature = selected_map_feature
        if selected_kind == "attraction" or selected_kind == "station":
            def selected_click(event, feature, **metadata):
                select_feature(feature, selected_kind, set_selected_key,
                               source=f"map:spatial_selected_{selected_kind}")
            overlays.append(selected_marker(selected_feature, selected_click))

    sync_map_overlays(map_widget, overlays)
    log_map_layer_state("spatial_analysis", map_widget)

    distance_table = [
        "<div class='table-wrap'><table class='event-table distance-table'><thead><tr>"
        "<th>景點（由近至遠）</th><th>公尺</th><th>公里</th>"
        "<th>≤1 km</th><th>≤2 km</th><th>≤3 km</th></tr></thead><tbody>"
    ]
    for row in rows:
        selected_mark = " class='selected-distance-row'" if row["id"] == selected_id else ""
        distance_table.append(
            f"<tr{selected_mark}><td data-label='景點'>{escape(row['name'])}</td>"
            f"<td data-label='公尺'>{row['distance_m']:.2f}</td>"
            f"<td data-label='公里'>{row['distance_km']:.3f}</td>"
            f"<td data-label='≤1 km'>{'是' if row['within_1km'] else '否'}</td>"
            f"<td data-label='≤2 km'>{'是' if row['within_2km'] else '否'}</td>"
            f"<td data-label='≤3 km'>{'是' if row['within_3km'] else '否'}</td></tr>"
        )
    distance_table.append("</tbody></table></div>")

    angle_table = [
        "<div class='table-wrap'><table class='event-table distance-table'><thead><tr>"
        "<th>景點（夾角由小至大）</th><th>代理岸線距離 m</th><th>海岸向海方位°</th>"
        "<th>波浪來向°</th><th>最小夾角°</th><th>探索性幾何阻隔</th></tr></thead><tbody>"
    ]
    selected_angle = next((row for row in orientation["rows"] if selected and row["id"] == selected["id"]), None)
    for row in orientation["rows"]:
        selected_mark = " class='selected-distance-row'" if selected and row["id"] == selected["id"] else ""
        normal_text = "暫無資料" if row["sea_normal_true_bearing_deg"] is None else f"{row['sea_normal_true_bearing_deg']:.1f}°"
        wave_text = "暫無資料" if row["wave_from_true_bearing_deg"] is None else f"{row['wave_from_true_bearing_deg']:.1f}°"
        angle_text = "暫無資料" if row["angular_difference_deg"] is None else f"{row['angular_difference_deg']:.1f}°"
        if row["geometry_blocked"] is None:
            blocked_text = "未判定"
        elif row["geometry_blocked"]:
            blocked_text = f"有（內部交長 {row['interior_intersection_m']:.0f} m）"
        else:
            blocked_text = "未超過交長門檻"
        angle_table.append(
            f"<tr{selected_mark}><td data-label='景點'>{escape(row['name'])}</td>"
            f"<td data-label='代理岸線距離 m'>{row['distance_to_proxy_m']:.1f}</td>"
            f"<td data-label='海岸向海方位°'>{normal_text}</td>"
            f"<td data-label='波浪來向°'>{wave_text}</td>"
            f"<td data-label='最小夾角°'>{angle_text}</td>"
            f"<td data-label='探索性幾何阻隔'>{blocked_text}</td></tr>"
        )
    angle_table.append("</tbody></table></div>")
    dafu_spatial_row = next((row for row in rows if "大福" in str(row.get("name", ""))), None)
    dafu_orientation_row = next((
        row for row in orientation["rows"]
        if dafu_spatial_row is not None and row.get("id") == dafu_spatial_row.get("id")
    ), None)
    dafu_proxy_distance = (
        f"{dafu_orientation_row['distance_to_proxy_m']:.1f} m"
        if dafu_orientation_row is not None else "未提供"
    )

    if is_simulation:
        observation_text = "自訂情境；不是觀測或預報，滑桿調整不呼叫 API。"
    else:
        observation_text = (
            f"浮標觀測時間：{event_time(observation.get('observed_at'))}；"
            f"API 最後成功擷取：{event_time(observation.get('last_successful_fetch_at'))}。"
        )

    detail_html = (
        "<details class='method-details'><summary>詳細研究方法與資料限制</summary>"
        "<p>景點來源為交通部觀光署、浮標來源為中央氣象署 46714D，底圖由內政部國土測繪中心提供。"
        "海岸朝向使用 2019-06 內政部 TOWN_MOI_1080617 琉球鄉行政區面外環代理，並非實測岸線。"
        "WGS 84（EPSG:4326）轉至 TWD97 TM2（EPSG:3826）做公尺分析。</p>"
        "<p>波向是 CWA 定義的波浪來向：真北 0°、順時針增加；夾角為 0–180° 最小夾角。"
        f"大福漁港距行政區面外環代理約 {dafu_proxy_distance}，港口形狀與行政區界可能造成偏差，"
        "代理距離不能當作真實岸際距離。</p>"
        "<p>探索性幾何阻隔由代理岸線沿波浪來向朝波源延伸 5,000 m，起點偏移 5 m，"
        "陸地面向內縮 5 m，射線內部交長大於 10 m 才列為相交。這不模擬波浪折射、繞射、淺化、礁盤、潮位或流場。"
        "1、2、3 km 是研究尺度，不是官方監測或安全範圍；角度及幾何結果不表示浪況、適遊性或下水安全。</p>"
        f"<p>資料來源：<a href='{escape(SPATIAL_ANALYSIS['source_urls']['attractions'][0])}'>交通部觀光署</a>；"
        f"<a href='{escape(SPATIAL_ANALYSIS['source_urls']['station'])}'>中央氣象署</a>；"
        "<a href='https://data.gov.tw/dataset/7441'>內政部鄉鎮市區界資料</a>。</p></details>"
    )

    with solara.Div(classes=["spatial-page"]):
        with solara.Div(classes=["panel-card", "spatial-controls"]):
            solara.Markdown("### 空間分析控制")
            with solara.Div(classes=["spatial-control-grid"]):
                solara.Select(
                    label="波向資料模式", value=wave_mode,
                    values=[{"title": "即時觀測（CWA 快取）", "value": "observation"},
                            {"title": "自訂波向模擬", "value": "simulation"}],
                    on_value=set_wave_mode,
                )
                solara.Select(
                    label="選擇景點", value=selected_id or "",
                    values=options,
                    on_value=lambda value: select_attraction(value or None, set_selected_key,
                                                              source="spatial_dropdown"),
                )
                solara.Button("清除選取", on_click=lambda: clear_selection(set_selected_key), outlined=True,
                              disabled=selected_key is None)
                solara.Select(
                    label="海岸取樣尺度", value=coastal_scale,
                    values=[{"title": "50 m", "value": 50},
                            {"title": "100 m", "value": 100},
                            {"title": "200 m", "value": 200}],
                    on_value=set_coastal_scale,
                )
                if is_simulation:
                    solara.SliderInt(
                        label="假設波浪來向（真北 0°，順時針）",
                        value=simulated_wave_direction, min=0, max=360, step=1,
                        on_value=set_simulated_wave_direction, thumb_label="always",
                    )
                else:
                    solara.Markdown(
                        f"**CWA 波浪來向：** {direction_text}｜{escape(direction_status)}<br/>"
                        f"{observation_text}"
                    )
            with solara.Div(classes=["layer-controls"]):
                solara.Checkbox(label="顯示 1／2／3 公里累積環域", value=show_buffers, on_value=set_show_buffers)
                solara.Checkbox(label="顯示所選景點至浮標距離線", value=show_distance_line, on_value=set_show_distance_line)
                solara.Checkbox(label="顯示代理海岸朝向圖層", value=show_coastal_orientation, on_value=set_show_coastal_orientation)
            if is_simulation:
                solara.Markdown("自訂波向為假設情境，不是觀測或預報；調整滑桿不會呼叫 API。")

        with solara.Div(classes=["spatial-layout"]):
            with solara.Div(classes=["panel-card", "spatial-map-panel"]):
                solara.Markdown("### 小琉球景點、代理岸線與浮標")
                solara.display(map_widget)
                solara.Markdown(
                    "**圖例**　<span class='legend-item'><i class='legend-line legend-wave'></i>波浪來向（指向波源；模擬改紫色）</span>　"
                    "<span class='legend-item'><i class='legend-line legend-normal'></i>代理海岸向海方向</span>　"
                    "<span class='legend-item'><i class='legend-line legend-distance'></i>景點至浮標距離</span><br/>"
                    "藍點：海岸景點；橘點：CWA 浮標；綠點：最近代理岸線。環域：綠 1 km、橘 2 km、紫 3 km（累積）。"
                )
                solara.Markdown(
                    "**提醒：** 海岸朝向是 2019 行政區面外環代理；大福漁港代理岸線距離偏大，約 155.7 m。"
                    "角度與幾何結果不代表實際浪況或安全程度。"
                )
            with solara.Div(classes=["panel-card", "spatial-info-panel"]):
                solara.Markdown("### 點位資訊")
                solara.Button("清除選取", on_click=lambda: clear_selection(set_selected_key), outlined=True,
                              disabled=selected_key is None)
                if selected:
                    solara.Markdown("**景點摘要**")
                    summary_lines = [
                        f"**景點：** {escape(selected['name'])}",
                        f"**至浮標直線距離：** {selected['distance_m']:.2f} m（{selected['distance_km']:.3f} km）",
                        f"**累積環域：** 1 km {'是' if selected['within_1km'] else '否'}、2 km {'是' if selected['within_2km'] else '否'}、3 km {'是' if selected['within_3km'] else '否'}",
                        f"**互斥距離組：** {escape(selected['exclusive_band'])}",
                        f"**代理岸線距離：** {selected_angle['distance_to_proxy_m']:.1f} m",
                        f"**向海法線：** {'暫無資料' if selected_angle['sea_normal_true_bearing_deg'] is None else format(selected_angle['sea_normal_true_bearing_deg'], '.1f') + '°'}",
                        f"**與波向最小夾角：** {'暫無資料' if selected_angle['angular_difference_deg'] is None else format(selected_angle['angular_difference_deg'], '.1f') + '°'}",
                        f"**資料狀態：** {escape(direction_status)}",
                    ]
                    solara.Markdown("<br/>".join(summary_lines))
                elif selected_key and selected_key.startswith("station:"):
                    buoy = STATIONS["features"][0]["properties"]
                    marine = marine_snapshot.get("data") or {}
                    solara.Markdown(
                        f"**CWA 浮標：** {escape(str(buoy.get('name') or '暫無資料'))}（{escape(str(buoy.get('station_code') or '站碼未提供'))}）  \n"
                        f"**觀測時間：** {escape(event_time(marine.get('observed_at')) if marine.get('observed_at') else '暫無資料')}  \n"
                        f"**浪高：** {show_value(marine.get('wave_height_m'), ' m')}；**週期：** {show_value(marine.get('wave_period_s'), ' s')}；**波向：** {show_value(marine.get('wave_direction_deg'), '°')}  \n"
                        f"**風速：** {show_value(marine.get('wind_speed_ms'), ' m/s')}；**風向：** {show_value(marine.get('wind_direction_deg'), '°')}；**海溫：** {show_value(marine.get('sea_temperature_c'), ' °C')}"
                    )
                else:
                    solara.Markdown(SELECTION_PROMPT)
                solara.Markdown("距離或方向關係不代表景點安全或適合下水。")
        with solara.Div(classes=["panel-card", "spatial-results"]):
            solara.Markdown("### 景點至浮標距離排序")
            solara.Markdown(
                "<div class='summary-grid spatial-distance-summary'>"
                f"<div class='summary-card'>景點數<strong>{summary['attraction_count']}</strong></div>"
                f"<div class='summary-card'>最近<strong>{summary['minimum_distance_m']:.1f} m</strong></div>"
                f"<div class='summary-card'>平均<strong>{summary['mean_distance_m']:.1f} m</strong></div>"
                f"<div class='summary-card'>最遠<strong>{summary['maximum_distance_m']:.1f} m</strong></div>"
                f"<div class='summary-card'>≤1 km<strong>{summary['within_1km_count']}</strong></div>"
                f"<div class='summary-card'>≤2 km<strong>{summary['within_2km_count']}</strong></div>"
                f"<div class='summary-card'>≤3 km<strong>{summary['within_3km_count']}</strong></div>"
                "</div>"
            )
            solara.Markdown("".join(distance_table))
            solara.Markdown(
                f"**景點數：** {summary['attraction_count']}　"
                f"**平均距離：** {summary['mean_distance_m']:.1f} m　"
                f"**距離組筆數：** 0–1 km {summary['exclusive_band_counts']['0–1 km（含 1 km 邊界）']}；"
                f">1–2 km {summary['exclusive_band_counts']['>1–2 km（含 2 km 邊界）']}；"
                f">2–3 km {summary['exclusive_band_counts']['>2–3 km（含 3 km 邊界）']}；"
                f">3 km {summary['exclusive_band_counts']['>3 km']}。"
            )
        with solara.Div(classes=["panel-card", "spatial-results"]):
            solara.Markdown("### 海岸朝向與波浪來向比較")
            solara.Markdown(
                f"**波向：** {direction_text}（{escape(direction_label)}）　"
                f"**{escape(direction_status)}**　**取樣尺度：** {coastal_scale} m"
            )
            solara.Markdown("".join(angle_table))
            solara.Markdown(
                "最小夾角只描述方位關係；探索性幾何阻隔不是波浪傳播或遮蔽模型。"
                "不可據此推論浪況、適遊性或下水安全。"
            )
            solara.Markdown(detail_html)

@solara.component
def Page():
    initial_mode = default_mode()
    data_mode, set_data_mode = solara.use_state(initial_mode)
    selected_id, set_selected_id = solara.use_state(None)
    show_attractions, set_show_attractions = solara.use_state(True)
    show_station, set_show_station = solara.use_state(True)
    show_coral, set_show_coral = solara.use_state(False)
    show_wave_watch, set_show_wave_watch = solara.use_state(True)
    spatial_selected_id, set_spatial_selected_id = solara.use_state(None)
    show_spatial_buffers, set_show_spatial_buffers = solara.use_state(True)
    show_spatial_line, set_show_spatial_line = solara.use_state(True)
    wave_mode, set_wave_mode = solara.use_state("observation")
    simulated_wave_direction, set_simulated_wave_direction = solara.use_state(0)
    coastal_scale, set_coastal_scale = solara.use_state(100)
    show_coastal_orientation, set_show_coastal_orientation = solara.use_state(True)
    active_tab, set_active_tab = solara.use_state(0)
    # 預設離線快照；首次進站不會呼叫 CWA、TDX 或 TDX Token API。
    initial_bundle = solara.use_memo(
        lambda: (get_bundle(SNAPSHOT_MODE) if initial_mode == SNAPSHOT_MODE
                 else get_page_bundle(LIVE_MODE, 0)),
        [],
    )
    marine_snapshot, set_marine_snapshot = solara.use_state(initial_bundle["marine"])
    tide_snapshot, set_tide_snapshot = solara.use_state(initial_bundle["tide"])
    wave_snapshot, set_wave_snapshot = solara.use_state(initial_bundle["wave_watch"])

    def load_live_datasets_for_tab(tab_index):
        # 只有正在看的頁面所需資料會進入 Live getter；服務 TTL 會去重。
        setters = {"marine": set_marine_snapshot, "tide": set_tide_snapshot,
                   "wave_watch": set_wave_snapshot}
        for dataset, snapshot in get_page_bundle(LIVE_MODE, tab_index).items():
            setters[dataset](snapshot)

    def select_tab(tab_index):
        if data_mode == LIVE_MODE:
            load_live_datasets_for_tab(tab_index)
        set_active_tab(tab_index)

    def change_data_mode(mode):
        if mode == data_mode:
            return
        if mode == SNAPSHOT_MODE:
            bundle = get_bundle(SNAPSHOT_MODE)
            set_marine_snapshot(bundle["marine"])
            set_tide_snapshot(bundle["tide"])
            set_wave_snapshot(bundle["wave_watch"])
        else:
            load_live_datasets_for_tab(active_tab)
        set_data_mode(mode)

    def refresh_dataset(dataset, setter):
        setter(get_dataset(data_mode, dataset, force_refresh=True))

    solara.Title("小琉球海象與海岸遊憩安全監控平台")
    solara.Style("""
    html, body, #root, #solara-main, .v-application, .v-application__wrap, .v-main { width:100%; max-width:100%; min-width:0; }
    *, *::before, *::after { box-sizing:border-box; }
    .site-shell { width:100%; max-width:1440px; margin:0 auto; padding:16px; min-width:0; }
    .site-header { background:#073b5c; color:#fff; border-radius:14px; padding:20px 24px; margin-bottom:14px; }
    .site-header h1 { color:#fff; margin:0 0 4px; font-size:clamp(1.35rem,2.4vw,2rem); line-height:1.25; }
    .site-header p { color:#c7e7f5; margin:0; }
    .page-navigation { display:flex; flex-wrap:wrap; gap:8px; width:100%; min-width:0; margin:0 0 14px; padding:10px; background:#eaf5fa; border-radius:12px; }
    .page-navigation .v-btn { min-width:0; max-width:100%; }
    .page-navigation .v-btn__content { white-space:normal; text-align:center; }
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
    .map-layout { display:grid; grid-template-columns:minmax(0,1.85fr) minmax(280px,1fr); gap:14px; align-items:start; min-width:0; width:100%; max-width:100%; }
    .panel-card { min-width:0; border:1px solid #d8e8ef; border-radius:12px; padding:14px; background:#fff; }
    .map-panel { min-width:0; }
    .layer-controls { display:flex; flex-wrap:wrap; gap:2px 14px; align-items:center; }
    .layer-controls .v-input { margin:0!important; padding:0!important; min-width:0; }
    .layer-controls .v-selection-control { min-height:34px!important; }
    .map-panel .jupyter-widgets,.map-panel .widget-subarea,.map-panel .leaflet-container { width:100%!important; min-width:0!important; max-width:100%!important; }
    .map-panel .jupyter-widgets { flex:1 1 auto!important; }
    .map-panel .jp-OutputArea,.map-panel .jp-OutputArea-child,.map-panel .widget-container,.spatial-map-panel .jp-OutputArea,.spatial-map-panel .jp-OutputArea-child,.spatial-map-panel .widget-container { width:100%!important; min-width:0!important; max-width:100%!important; }
    .chart-wrap,.table-wrap { display:block; width:100%; min-width:0; max-width:100%; }
    .tide-chart { display:block; width:100%; height:auto; }
    .tide-chart-empty { padding:18px; color:#526c7a; background:#f7fafc; border-radius:8px; }
    .event-table { width:100%; max-width:100%; table-layout:fixed; border-collapse:collapse; margin:8px 0; font-size:.94rem; }
    .event-table th,.event-table td { border-bottom:1px solid #d8e8ef; text-align:left; padding:8px 6px; white-space:normal; overflow-wrap:anywhere; }
    .wave-summary-card { margin:8px 0; padding:13px; border:1px solid #c9dce8; border-left:5px solid #1463c5; border-radius:10px; background:#f2f8fc; }
    .wave-summary-card strong { color:#073b5c; }
    .spatial-page { display:flex; flex-direction:column; gap:14px; width:100%; min-width:0; }
    .spatial-controls { width:100%; }
    .spatial-control-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; align-items:end; width:100%; }
    .spatial-control-grid > * { min-width:0; }
    .spatial-layout { display:grid; grid-template-columns:minmax(0,1.86fr) minmax(280px,1fr); gap:14px; align-items:start; min-width:0; width:100%; }
    .spatial-map-panel,.spatial-info-panel { min-width:0; }
    .spatial-results { width:100%; min-width:0; }
    .spatial-summary { grid-template-columns:repeat(2,minmax(0,1fr)); }
    .distance-table { width:100%; table-layout:fixed; font-size:.78rem; overflow-wrap:anywhere; }
    .distance-table th,.distance-table td { padding:6px 4px; word-break:break-all; }
    .selected-distance-row { background:#edf7fc; font-weight:700; }
    .legend-item { display:inline-flex; align-items:center; gap:5px; white-space:nowrap; }
    .legend-line { display:inline-block; width:26px; border-top:4px solid; }
    .legend-wave { border-color:#c51b8a; border-top-style:dashed; }
    .legend-normal { border-color:#008f68; border-top-style:solid; }
    .legend-distance { border-color:#d68a00; border-top-style:dotted; }
    .method-details { margin-top:12px; padding:10px 12px; border:1px solid #d8e8ef; border-radius:8px; background:#f8fbfd; }
    .method-details summary { cursor:pointer; color:#073b5c; font-weight:700; }
    .method-details p { margin:10px 0 4px; }
    .spatial-map-panel .leaflet-container { width:100%!important; min-width:0!important; max-width:100%!important; }
    .history-controls { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px; align-items:end; margin:10px 0 14px; }
    .history-controls > *,.history-panel { min-width:0; }
    .history-panel { border:1px solid #d8e8ef; border-radius:10px; padding:10px; background:#fff; }
    .history-chart-grid,.history-rose-grid { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px; width:100%; min-width:0; margin:8px 0 16px; }
    .history-chart { display:block; width:100%; height:auto; }
    .chart-mobile { display:none; }
    .chart-desktop,.chart-mobile { width:100%; min-width:0; max-width:100%; }
    .coastal-mobile-cards { display:grid; grid-template-columns:minmax(0,1fr); gap:8px; }
    .coastal-mobile-card { min-width:0; padding:10px; border:1px solid #d8e8ef; border-radius:9px; background:#fff; }
    .coastal-mobile-card h4 { margin:0 0 3px; color:#073b5c; }
    .coastal-mobile-card p { margin:0 0 7px; color:#526c7a; font-size:.8rem; }
    .coastal-bin { display:flex; justify-content:space-between; align-items:center; gap:8px; padding:4px 0; border-top:1px solid #edf2f5; font-size:.78rem; }
    .coastal-bin span { display:inline-flex; align-items:center; gap:6px; }
    .coastal-bin i { display:inline-block; width:11px; height:11px; border-radius:2px; }
    .history-axis { fill:#526c7a; font-size:11px; }
    .history-unit { fill:#526c7a; font-size:12px; }
    .history-sector { fill:#334e5c; font-size:10px; }
    .history-rose { display:block; width:min(100%,390px); height:auto; margin:0 auto; }
    .history-rose-center { fill:#073b5c; font-weight:700; font-size:11px; }
    .history-empty-chart { padding:18px; color:#526c7a; background:#f7fafc; border-radius:8px; }
    .history-table-wrap { display:block; width:100%; max-width:100%; min-width:0; margin:8px 0 14px; }
    .history-table { width:100%; max-width:100%; min-width:0; table-layout:fixed; border-collapse:collapse; font-size:.86rem; }
    .history-table th,.history-table td { border-bottom:1px solid #d8e8ef; padding:7px 8px; text-align:left; white-space:normal; overflow-wrap:anywhere; }
    .history-table th { color:#073b5c; background:#f2f8fc; }
    .rose-counts { display:grid; grid-template-columns:repeat(4,minmax(0,1fr)); gap:5px; margin:8px 0; }
    .rose-counts > div { display:flex; justify-content:space-between; gap:5px; padding:5px 7px; border-radius:6px; background:#f2f8fc; font-size:.8rem; }
    .rose-counts span { text-align:right; }
    .history-pagination { display:flex; align-items:center; justify-content:center; gap:12px; padding:6px 0 16px; }
    .history-page-range { color:#526c7a; font-size:.85rem; margin:4px 0; }
    @media(max-width:1050px) { .spatial-layout { grid-template-columns:minmax(0,1.86fr) minmax(250px,1fr); } }
    @media(max-width:1050px) { .marine-weather-grid { grid-template-columns:repeat(3,minmax(0,1fr)); } }
    @media(max-width:760px) {
      .site-shell { padding:9px; }
      .site-header { padding:16px; }
      .page-navigation { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:7px; padding:8px; }
      .page-navigation .v-btn { width:100%; min-height:42px; height:auto!important; padding:6px 8px!important; }
      .map-layout { display:flex; flex-direction:column; gap:10px; }
      .panel-card,.map-panel,.map-info,.spatial-map-panel,.spatial-info-panel,.spatial-results { width:100%; max-width:100%; min-width:0; }
      .spatial-layout { grid-template-columns:minmax(0,1fr); gap:10px; }
      .spatial-control-grid,.history-controls { grid-template-columns:minmax(0,1fr); gap:6px; }
      .history-chart-grid,.history-rose-grid { grid-template-columns:minmax(0,1fr); gap:9px; }
      .rose-counts { grid-template-columns:repeat(2,minmax(0,1fr)); }
      .marine-weather-grid { grid-template-columns:repeat(2,minmax(0,1fr)); gap:7px; }
      .weather-card,.summary-card { padding:10px; }
      .summary-grid { grid-template-columns:1fr; }
      .map-panel .leaflet-container,.spatial-map-panel .leaflet-container { width:100%!important; min-width:0!important; max-width:100%!important; height:420px!important; }
      .jupyter-widgets,.widget-subarea,.leaflet-container,.leaflet-control-container { max-width:100%; }
      .event-table,.history-table { display:block; width:100%; min-width:0; }
      .event-table thead,.history-table thead { display:none; }
      .event-table tbody,.history-table tbody { display:grid; grid-template-columns:minmax(0,1fr); gap:8px; width:100%; }
      .event-table tr,.history-table tr { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:0; width:100%; min-width:0; border:1px solid #d8e8ef; border-radius:8px; background:#fff; overflow-wrap:anywhere; }
      .event-table td,.event-table th,.history-table td,.history-table th { display:block; min-width:0; padding:8px; border-bottom:1px solid #e5eef2; font-size:.82rem; white-space:normal; overflow-wrap:anywhere; word-break:normal; }
      .event-table td::before,.history-table td::before { display:block; margin-bottom:3px; color:#526c7a; font-size:.72rem; font-weight:700; content:attr(data-label); }
      .key-value-table tr { grid-template-columns:minmax(0,1fr); }
      .key-value-table th { color:#073b5c; background:#f2f8fc; }
      .distance-table { table-layout:auto; font-size:.82rem; }
      .history-pagination { flex-wrap:wrap; }
      .legend-item { margin:3px 7px 3px 0; white-space:normal; }
      .site-shell,.page-content,.map-layout,.spatial-page,.spatial-layout,.history-controls,.history-chart-grid,.history-rose-grid { min-width:0; max-width:100%; }
    }
    @media(max-width:900px) {
      .history-chart-grid,.history-rose-grid { grid-template-columns:minmax(0,1fr); }
    }
    @media(max-width:600px) {
      .chart-desktop { display:none; }
      .chart-mobile { display:block; }
    }
    @media(max-width:380px) {
      .site-shell { padding:7px; }
      .site-header { padding:13px; }
      .panel-card { padding:10px; }
      .event-table tr,.history-table tr { grid-template-columns:minmax(0,1fr); }
      .event-table td,.event-table th,.history-table td,.history-table th { padding:7px 8px; }
    }
    """)
    with solara.Div(classes=["site-shell"]):
        with solara.Div(classes=["site-header"]):
            solara.Markdown("<h1>小琉球海象與海岸遊憩安全監控平台</h1><p>Liuqiu Marine Monitoring</p>")
        # 導覽按鈕與頁面內容分屬不同容器，避免內容被放進 Vuetify Tabs 標頭列。
        with solara.Div(classes=["page-navigation"]):
            solara.Button("即時監測", on_click=lambda: select_tab(0), color="#073b5c" if active_tab == 0 else None, outlined=active_tab != 0)
            solara.Button("海岸遊憩地圖", on_click=lambda: select_tab(1), color="#073b5c" if active_tab == 1 else None, outlined=active_tab != 1)
            solara.Button("潮汐預報", on_click=lambda: select_tab(2), color="#073b5c" if active_tab == 2 else None, outlined=active_tab != 2)
            solara.Button("長浪監測", on_click=lambda: select_tab(3), color="#073b5c" if active_tab == 3 else None, outlined=active_tab != 3)
            solara.Button("空間分析", on_click=lambda: select_tab(4), color="#073b5c" if active_tab == 4 else None, outlined=active_tab != 4)
            solara.Button("歷史海象分析", on_click=lambda: select_tab(5), color="#073b5c" if active_tab == 5 else None, outlined=active_tab != 5)
        with solara.Div(classes=["panel-card", "data-mode-panel"]):
            solara.Markdown("### 全站資料模式")
            solara.Button("快照模式（離線展示）", on_click=lambda: change_data_mode(SNAPSHOT_MODE),
                          color="#073b5c" if data_mode == SNAPSHOT_MODE else None,
                          outlined=data_mode != SNAPSHOT_MODE)
            solara.Button("即時模式（使用 API）", on_click=lambda: change_data_mode(LIVE_MODE),
                          color="#073b5c" if data_mode == LIVE_MODE else None,
                          outlined=data_mode != LIVE_MODE)
            if has_invalid_environment_mode():
                solara.Warning("MARINE_DATA_MODE 僅接受 live 或 snapshot；已保守使用 Snapshot。")
            if data_mode == SNAPSHOT_MODE:
                marine_data = marine_snapshot.get("data") or {}
                tide_data = tide_snapshot.get("data") or {}
                tide_events = tide_data.get("events") or []
                wave_data = (wave_snapshot.get("data") or {}).get("liuqiu_monitoring") or {}
                marine_observed = event_time(marine_data.get("observed_at")) if marine_data else "未取得"
                tide_range = (f"{event_time(tide_events[0].get('datetime'))} 至 {event_time(tide_events[-1].get('datetime'))}"
                              if tide_events else "未取得")
                wave_update = escape(wave_data.get("raw_update_time") or "未提供") if wave_data else "未取得"
                marine_capture = snapshot_capture_display(marine_snapshot)
                tide_capture = snapshot_capture_display(tide_snapshot)
                wave_capture = snapshot_capture_display(wave_snapshot)
                solara.Warning("目前為快照模式：資料非即時；不會呼叫 CWA 海象／潮汐 API、TDX 長浪 API 或 TDX Token API。")
                solara.Markdown(
                    f"海象觀測時間：{marine_observed}（中央氣象署 O-B0075-001）；來源擷取時間：{marine_capture}。  \n"
                    f"琉球潮汐預報有效時間：{tide_range}（中央氣象署 F-A0021-001）；來源擷取時間：{tide_capture}。  \n"
                    f"長浪原始更新時間：{wave_update}（TDX Wave Watch）；來源擷取時間：{wave_capture}。  \n"
                    "檔案修改時間只代表檔案系統資訊，不代表 API 擷取時間；固定快照不是即時資料。"
                )
            else:
                solara.Info("目前為即時模式；進入各即時資料頁時才檢查既有共用 TTL 快取。歷史頁及景點選取不觸發 API；無背景輪詢。")
        with solara.Div(classes=["page-content"]):
            if active_tab == 0:
                MarineTab(marine_snapshot, tide_snapshot,
                          lambda: refresh_dataset("marine", set_marine_snapshot),
                          wave_snapshot, lambda: select_tab(3), data_mode)
            elif active_tab == 1:
                MapTab(selected_id, set_selected_id, show_attractions, set_show_attractions,
                       show_station, set_show_station, show_coral, set_show_coral,
                       show_wave_watch, set_show_wave_watch, wave_snapshot,
                       marine_snapshot)
            elif active_tab == 2:
                TideTab(tide_snapshot, lambda: refresh_dataset("tide", set_tide_snapshot), data_mode)
            elif active_tab == 3:
                WaveWatchTab(wave_snapshot, lambda: refresh_dataset("wave_watch", set_wave_snapshot), data_mode)
            elif active_tab == 4:
                SpatialAnalysisTab(spatial_selected_id, set_spatial_selected_id,
                                   show_spatial_buffers, set_show_spatial_buffers,
                                   show_spatial_line, set_show_spatial_line,
                                   marine_snapshot, wave_mode, set_wave_mode,
                                   simulated_wave_direction, set_simulated_wave_direction,
                                   coastal_scale, set_coastal_scale,
                                   show_coastal_orientation, set_show_coastal_orientation)
            else:
                HistoryTab()
