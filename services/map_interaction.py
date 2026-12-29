"""Pure helpers for session-local selection in the interactive maps."""

from __future__ import annotations

import logging
from typing import Callable, Mapping


SELECTION_PROMPT = "請點選地圖上的景點或監測點，以查看詳細資料"
_LOGGER = logging.getLogger("liuqiu.map_interaction")
_LOGGER.disabled = True  # 完成驗收後停用暫時診斷訊息，避免正式環境逐次輸出互動紀錄。
def bind_geojson_click(layer, callback):
    """Register a click callback using ipyleaflet's supported event API.

    In ipyleaflet 0.20.0 ``on_click`` is a method, not a constructor trait.
    Passing it to ``GeoJSON(...)`` is silently ignored by traitlets.
    """
    layer.on_click(callback)
    _LOGGER.debug("geojson_click_bound layer=%s callbacks=%d", getattr(layer, "name", ""),
                  len(getattr(getattr(layer, "_click_callbacks", None), "callbacks", ())))
    return layer


def selection_key(kind: str, properties: Mapping[str, object] | None) -> str | None:
    """Create a stable typed key so coincident layers remain distinguishable."""
    if kind not in {"attraction", "station", "wave_watch", "coral"} or not properties:
        return None
    identity = properties.get("id") or properties.get("station_code") or properties.get("name")
    return f"{kind}:{identity}" if identity else None


def select_feature(feature: Mapping[str, object] | None, kind: str,
                   set_selection: Callable[[str | None], object], *, source: str = "map") -> str | None:
    properties = (feature or {}).get("properties") or {}
    key = selection_key(kind, properties if isinstance(properties, Mapping) else None)
    if key:
        _LOGGER.debug("selection_update source=%s kind=%s feature_id=%s selected_key=%s",
                     source, kind, key.split(":", 1)[1], key)
        set_selection(key)
    else:
        _LOGGER.debug("selection_rejected source=%s kind=%s reason=missing_feature_identity", source, kind)
    return key


def select_attraction(attraction_id: str | None,
                      set_selection: Callable[[str | None], object], *, source: str = "dropdown") -> str | None:
    key = selection_key("attraction", {"id": attraction_id}) if attraction_id else None
    _LOGGER.debug("selection_update source=%s dropdown_value=%r value_type=%s selected_key=%s",
                 source, attraction_id, type(attraction_id).__name__, key)
    set_selection(key)
    return key


def clear_selection(set_selection: Callable[[str | None], object], *, source: str = "clear_button") -> None:
    _LOGGER.debug("selection_cleared source=%s", source)
    set_selection(None)


def log_info_panel_update(page: str, selected_key: str | None, found: bool) -> None:
    """Temporary, credential-free diagnostic for the rendered selection panel."""
    _LOGGER.debug("info_panel_update page=%s selected_key=%s feature_found=%s",
                 page, selected_key, found)


def log_map_layer_state(page: str, map_widget) -> None:
    """Record the overlay list after each page render without logging feature payloads."""
    layers = list(getattr(map_widget, "layers", ()))
    names = [str(getattr(layer, "name", "")) for layer in layers[1:]]
    _LOGGER.debug("map_layers page=%s overlay_count=%d names=%s",
                 page, len(names), "|".join(names))


def selected_feature_key(kind: str, feature: Mapping[str, object]) -> str | None:
    props = feature.get("properties") or {}
    return selection_key(kind, props if isinstance(props, Mapping) else None)


def format_data_value(value: object, unit: str = "") -> str:
    if value is None or value == "":
        return "暫無資料"
    return f"{value}{unit}"


def map_overlays_are_noninteractive(layer_name: str) -> bool:
    """Decorative geometry never captures a point click."""
    return layer_name.startswith(("buffer:", "coast:", "normal:", "wave-arrow:", "distance:"))
