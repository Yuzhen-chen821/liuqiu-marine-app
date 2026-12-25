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

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data" / "processed"


def load_geojson(filename):
    with (DATA_DIR / filename).open(encoding="utf-8") as file:
        return json.load(file)


# 模組載入時讀取一次；元件重繪不會重新讀檔。
ATTRACTIONS = load_geojson("attractions.geojson")
STATIONS = load_geojson("stations.geojson")
CORAL = load_geojson("coral_monitoring.geojson")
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
    return datetime.fromisoformat(value).astimezone(ZoneInfo("Asia/Taipei")).strftime("%Y-%m-%d %H:%M %Z")


def event_height(event):
    if not event or event.get("height_cm") is None:
        return "暫無資料"
    return f"{event['height_cm']:g} cm"


def tide_chart_svg(events):
    """繪製實際高潮／低潮事件點，不連線或插值。"""
    if not events:
        return "<div class='tide-chart-empty'>未來 48 小時沒有可顯示的預報事件。</div>"
    width, height = 760, 260
    left, right, top, bottom = 72, 26, 22, 58
    plot_width, plot_height = width - left - right, height - top - bottom
    start = datetime.fromisoformat(events[0]["datetime"])
    end = datetime.fromisoformat(events[-1]["datetime"])
    if end <= start:
        end = start + timedelta(hours=1)
    span = max((end - start).total_seconds(), 1)
    values = [event["height_cm"] for event in events if event.get("height_cm") is not None]
    low = min(values, default=0)
    high = max(values, default=1)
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
    parts.append(f"<text x='16' y='{top + plot_height/2:.1f}' transform='rotate(-90 16 {top + plot_height/2:.1f})' text-anchor='middle' font-size='12' fill='#526c7a'>潮高（cm，相對當地平均海平面）</text>")
    for event in events:
        dt = datetime.fromisoformat(event["datetime"])
        x = left + (dt - start).total_seconds() / span * plot_width
        value = event.get("height_cm")
        y = top + (high - value) / (high - low) * plot_height if value is not None else top + plot_height / 2
        color = "#1687d9" if event["tide"] == "滿潮" else "#e07829"
        label = "滿" if event["tide"] == "滿潮" else "乾"
        tip = escape(f"{event_time(event['datetime'])} {event['tide']} {event_height(event)}")
        parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='5' fill='{color}'><title>{tip}</title></circle>")
        parts.append(f"<text x='{x:.1f}' y='{height-bottom+17}' text-anchor='middle' font-size='10' fill='#344f5d'>{dt.strftime('%m/%d %H:%M')}</text>")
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
def Page():
    selected_id, set_selected_id = solara.use_state(ATTRACTION_IDS[0])
    show_attractions, set_show_attractions = solara.use_state(True)
    show_station, set_show_station = solara.use_state(True)
    show_coral, set_show_coral = solara.use_state(False)
    initial_marine_snapshot = solara.use_memo(get_marine_data, [])
    marine_snapshot, set_marine_snapshot = solara.use_state(initial_marine_snapshot)
    initial_tide_snapshot = solara.use_memo(get_tide_data, [])
    tide_snapshot, set_tide_snapshot = solara.use_state(initial_tide_snapshot)
    selected = ATTRACTION_BY_ID[selected_id]
    p = selected["properties"]

    solara.Title("小琉球海象與海岸遊憩安全監控平台")
    solara.Style("""
    html, body, #root, #solara-main { width:100%; max-width:100%; }
    *, *::before, *::after { box-sizing:border-box; }
    .marine-shell { width:100%; max-width:1440px; margin:0 auto; padding:16px; }
    .marine-header { background:#073b5c; color:white; border-radius:12px; padding:18px 24px; margin-bottom:14px; }
    .marine-header h1 { margin:0 0 4px; font-size:clamp(1.3rem,2.3vw,2rem); }
    .marine-weather { margin-bottom:14px; min-width:0; }
    .marine-weather-grid { display:grid; grid-template-columns:repeat(6,minmax(0,1fr)); gap:8px; margin:10px 0; }
    .weather-card { min-width:0; background:#f0f8fc; border:1px solid #d5eaf3; border-radius:10px; padding:10px 12px; display:flex; flex-direction:column; gap:5px; }
    .weather-card small { color:#526c7a; font-size:.82rem; }
    .weather-card strong { color:#073b5c; font-size:1.08rem; overflow-wrap:anywhere; }
    .tide-section { margin:0 0 14px; padding:14px; min-width:0; border:1px solid #d8e8ef; border-radius:12px; background:#fff; }
    .tide-summary { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:8px; margin:10px 0; }
    .tide-event-card { min-width:0; border-radius:10px; padding:12px; background:#f0f8fc; border:1px solid #d5eaf3; }
    .tide-event-card strong { display:block; margin-top:4px; color:#073b5c; font-size:1.08rem; }
    .tide-chart-wrap { width:100%; overflow-x:auto; }
    .tide-chart { display:block; width:100%; min-width:560px; height:auto; }
    .tide-chart-empty { padding:18px; color:#526c7a; background:#f7fafc; border-radius:8px; }
    .tide-table { width:100%; border-collapse:collapse; margin:8px 0; font-size:.92rem; }
    .tide-table th,.tide-table td { border-bottom:1px solid #d8e8ef; text-align:left; padding:7px 5px; }
    .tide-table-wrap { width:100%; overflow-x:auto; }
    .marine-layout { display:grid; grid-template-columns:minmax(0, 13fr) minmax(0, 7fr); gap:14px; align-items:start; width:100%; }
    .marine-card { min-width:0; width:100%; border:1px solid #d8e8ef; border-radius:12px; padding:14px; background:white; }
    .marine-map { min-width:0; }
    .marine-layer-controls { display:flex; flex-wrap:wrap; gap:2px 14px; align-items:center; }
    .marine-layer-controls .v-input { margin:0!important; padding:0!important; min-width:0; }
    .marine-layer-controls .v-selection-control { min-height:34px!important; }
    .marine-map .jupyter-widgets, .marine-map .widget-subarea, .marine-map .leaflet-container { width:100%!important; min-width:0!important; max-width:100%!important; }
    .marine-map .jupyter-widgets { flex:1 1 0!important; }
    @media(max-width:1000px) { .marine-weather-grid{grid-template-columns:repeat(3,minmax(0,1fr))} }
    @media(max-width:760px) { .marine-shell{padding:9px}.marine-layout{display:flex;flex-direction:column;gap:10px}.marine-map,.marine-side{width:100%}.marine-header{padding:16px}.marine-weather-grid{grid-template-columns:repeat(2,minmax(0,1fr))}.leaflet-container{height:500px!important} }
    """)
    with solara.Div(classes=["marine-shell"]):
        with solara.Div(classes=["marine-header"]):
            solara.Markdown("<h1 style='color:#ffffff'>小琉球海象與海岸遊憩安全監控平台</h1><p style='color:#d8efff;margin:0'>Liuqiu Marine Monitoring</p>")
        with solara.Div(classes=["marine-weather"]):
            data = marine_snapshot.get("data") or {}
            if not marine_snapshot.get("data"):
                solara.Warning("目前無法取得小琉球浮標資料。" + (f"原因：{marine_snapshot.get('last_error')}" if marine_snapshot.get("last_error") else "請稍後重試。"))
            elif marine_snapshot.get("stale"):
                solara.Warning(f"資料已過期，顯示最後一次成功資料。觀測時間：{data.get('observed_at') or '未提供'}；錯誤：{marine_snapshot.get('last_error') or '未提供'}")
            else:
                solara.Info(f"即時資料｜浮標觀測時間：{data.get('observed_at') or '未提供'}｜最後成功取得：{marine_snapshot.get('last_successful_fetch_at') or '未提供'}")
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
            solara.Button("手動更新海象資料", on_click=lambda: set_marine_snapshot(get_marine_data(force_refresh=True)), color="primary")
            solara.Markdown(f"資料來源：中央氣象署 O-B0075-001｜呼叫 {marine_snapshot.get('counts', {}).get('attempts', 0)} 次｜觀測值只代表浮標位置，不構成下水安全判斷。")
        with solara.Div(classes=["tide-section"]):
            tide_data = tide_snapshot.get("data") or {}
            if tide_data is None or not tide_snapshot.get("data"):
                solara.Warning("目前無法取得琉球鄉潮汐預報。" + (f"原因：{tide_snapshot.get('last_error')}" if tide_snapshot.get("last_error") else "請稍後重試。"))
            elif tide_snapshot.get("stale"):
                solara.Warning(f"潮汐預報資料已過期，顯示最後成功資料。錯誤：{tide_snapshot.get('last_error') or '未提供'}")
            else:
                solara.Info(f"琉球鄉潮汐預報｜資料取得時間：{tide_snapshot.get('last_successful_fetch_at') or '未提供'}")
            next_tides = upcoming_events(tide_data)
            high_tide = next_tides["next_high"]
            low_tide = next_tides["next_low"]
            solara.Markdown("### 潮汐預報｜屏東縣琉球鄉")
            solara.Markdown(
                "<div class='tide-summary'>"
                f"<div class='tide-event-card'>下一次滿潮<strong>{event_time(high_tide.get('datetime')) if high_tide else '暫無資料'}</strong>{event_height(high_tide)}</div>"
                f"<div class='tide-event-card'>下一次乾潮<strong>{event_time(low_tide.get('datetime')) if low_tide else '暫無資料'}</strong>{event_height(low_tide)}</div>"
                "</div>"
            )
            solara.Markdown("#### 未來 48 小時滿乾潮事件圖（只標示 CWA 預報事件，不代表逐時潮高）")
            with solara.Div(classes=["tide-chart-wrap"]):
                solara.Markdown(tide_chart_svg(next_tides["events_48h"]))
            rows = ["<div class='tide-table-wrap'><table class='tide-table'><thead><tr><th>時間（臺北）</th><th>事件</th><th>潮高（cm）</th></tr></thead><tbody>"]
            for event in next_tides["events_48h"]:
                rows.append(f"<tr><td>{escape(event_time(event['datetime']))}</td><td>{escape(event['tide'])}</td><td>{escape(event_height(event))}</td></tr>")
            if not next_tides["events_48h"]:
                rows.append("<tr><td colspan='3'>未來 48 小時沒有可顯示的預報事件。</td></tr>")
            rows.append("</tbody></table></div>")
            solara.Markdown("#### 滿乾潮預報事件表")
            solara.Markdown("".join(rows))
            solara.Button("更新潮汐預報", on_click=lambda: set_tide_snapshot(get_tide_data(force_refresh=True)), color="primary")
            solara.Markdown(f"資料來源：中央氣象署 F-A0021-001｜預報地點：{tide_data.get('location_name', '屏東縣琉球鄉')}（{tide_data.get('location_id', '10013220')}）｜潮高：AboveLocalMSL，相對當地平均海平面，cm｜API 呼叫 {tide_snapshot.get('counts', {}).get('attempts', 0)} 次。")
        with solara.Div(classes=["marine-layout"]):
            with solara.Div(classes=["marine-card", "marine-map"]):
                solara.Markdown("### 互動地圖")
                with solara.Div(classes=["marine-layer-controls"]):
                    solara.Checkbox(label=f"海岸景點（{len(ATTRACTIONS['features'])}）", value=show_attractions, on_value=set_show_attractions)
                    solara.Checkbox(label=f"浮標（{len(STATIONS['features'])}）", value=show_station, on_value=set_show_station)
                    solara.Checkbox(label=f"珊瑚監測（{len(CORAL['features'])}）", value=show_coral, on_value=set_show_coral)
                map_widget = create_map(selected)
                def handle_click(**kwargs):
                    props = (kwargs.get("feature") or {}).get("properties", {})
                    clicked = props.get("id")
                    if clicked in ATTRACTION_BY_ID:
                        set_selected_id(clicked)
                if show_attractions:
                    layer = GeoJSON(data=ATTRACTIONS, name="海岸遊憩景點", point_style=marker_style("#1687d9", 9), on_click=handle_click)
                    map_widget.add(layer)
                if show_station:
                    layer = GeoJSON(data=STATIONS, name="海象觀測浮標", point_style=marker_style("#f28c28", 11))
                    map_widget.add(layer)
                if show_coral:
                    layer = GeoJSON(data=CORAL, name="珊瑚生態監測點", point_style=marker_style("#2f9e62", 8))
                    map_widget.add(layer)
                solara.display(map_widget)
            with solara.Div(classes=["marine-card", "marine-side"]):
                solara.Markdown("### 景點資訊")
                options = [{"title": f["properties"]["name"], "value": f["properties"]["id"]} for f in ATTRACTIONS["features"]]
                solara.Select(label="選擇景點", value=selected_id, values=options, on_value=set_selected_id)
                solara.Markdown(f"**景點名稱：** {p.get('name') or '未提供'}  \n**經度：** {p.get('longitude', '未提供')}  \n**緯度：** {p.get('latitude', '未提供')}  \n**類型：** {p.get('category') or '未提供'}  \n**簡介：** {(p.get('description') or '未提供')[:180]}{'…' if len(p.get('description') or '') > 180 else ''}  \n**座標用途：** {p.get('location_type') or '未提供'}  \n**資料更新時間：** {p.get('source_updated_at') or '未提供'}  \n**資料來源：** [交通部觀光署]({p.get('source')})")
                if len(p.get("description") or "") > 180:
                    with solara.Details("閱讀完整景點介紹"):
                        solara.Markdown(p["description"])
                solara.Markdown("### 圖例\n🔵 海岸遊憩景點　🟠 海象觀測浮標　🟢 珊瑚生態監測點")
                buoy = STATIONS["features"][0]["properties"]
                solara.Markdown(f"### 浮標位置\n**{buoy['name']}（{buoy['station_code']}）**  \n經緯度：{buoy['longitude']}, {buoy['latitude']}  \n[中央氣象署來源]({buoy['source']})")
                solara.Markdown("### 資料來源與使用限制\n- 景點：交通部觀光署\n- 海象觀測：中央氣象署 O-B0075-001\n- 珊瑚監測：海洋保育署\n- 底圖：內政部國土測繪中心\n\n海象數值是浮標位置觀測，不代表岸際狀況，也不構成下水安全判斷。")
