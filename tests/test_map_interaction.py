from __future__ import annotations

import ast
import logging
from pathlib import Path
import unittest
from unittest import mock

from ipyleaflet import GeoJSON
from services import marine_api, tide_api, wave_watch_api
from services.map_interaction import (
    SELECTION_PROMPT,
    bind_geojson_click,
    clear_selection,
    format_data_value,
    map_overlays_are_noninteractive,
    select_attraction,
    select_feature,
)


class MapInteractionTests(unittest.TestCase):
    def test_temporary_interaction_diagnostics_are_disabled(self):
        self.assertTrue(logging.getLogger("liuqiu.map_interaction").disabled)

    def test_ipyleaflet_geojson_click_is_registered_with_method_and_receives_feature(self):
        state = {"value": None}
        feature = {"type": "Feature", "properties": {"id": "a-1", "name": "Site"}}
        layer = GeoJSON(data={"type": "FeatureCollection", "features": [feature]})

        def handle_click(event, feature, **metadata):
            select_feature(feature, "attraction", lambda value: state.update(value=value), source="test")

        bind_geojson_click(layer, handle_click)

        self.assertIn(handle_click, layer._click_callbacks.callbacks)
        layer._click_callbacks(event="click", feature=feature, coordinates=[22.3, 120.3])
        self.assertEqual(state["value"], "attraction:a-1")

    def test_dropdown_ids_match_geojson_ids_as_strings(self):
        import app

        ids = [feature["properties"]["id"] for feature in app.ATTRACTIONS["features"]]
        self.assertTrue(all(isinstance(item, str) for item in ids))
        self.assertEqual(ids, app.ATTRACTION_IDS)
        for attraction_id in ids:
            self.assertEqual(
                app.selected_feature_from_layers(f"attraction:{attraction_id}", [("attraction", app.ATTRACTIONS)])[1]["properties"]["id"],
                attraction_id,
            )

    def test_map_click_and_dropdown_selection_are_bidirectionally_compatible(self):
        state = {"value": None}
        setter = lambda value: state.update(value=value)
        feature = {"properties": {"id": "a-1", "name": "Site"}}
        self.assertEqual(select_feature(feature, "attraction", setter), "attraction:a-1")
        self.assertEqual(state["value"], "attraction:a-1")
        self.assertEqual(select_attraction("a-2", setter), "attraction:a-2")
        self.assertEqual(state["value"], "attraction:a-2")
        select_attraction(None, setter)
        self.assertIsNone(state["value"])

    def test_clear_selection_and_initial_prompt(self):
        state = {"value": "attraction:a-1"}
        clear_selection(lambda value: state.update(value=value))
        self.assertIsNone(state["value"])
        self.assertEqual(SELECTION_PROMPT, "請點選地圖上的景點或監測點，以查看詳細資料")

    def test_overlapping_station_and_wave_monitoring_remain_distinguishable(self):
        feature = {"properties": {"id": "same-location"}}
        self.assertEqual(select_feature(feature, "station", lambda _: None), "station:same-location")
        self.assertEqual(select_feature(feature, "wave_watch", lambda _: None), "wave_watch:same-location")

    def test_missing_values_are_explicit_and_never_inferred(self):
        self.assertEqual(format_data_value(None, " m"), "暫無資料")
        self.assertEqual(format_data_value("", ""), "暫無資料")
        self.assertEqual(format_data_value(0, " m"), "0 m")
        self.assertEqual(format_data_value(1.2, " m"), "1.2 m")

    def test_session_selection_isolated_and_map_interactions_do_not_call_apis(self):
        from app import sync_map_overlays

        session_a = {"value": None}
        session_b = {"value": None}
        class FakeMap:
            def __init__(self):
                self.layers = [object()]
                self.base = self.layers[0]

            def remove_layer(self, layer):
                self.layers.remove(layer)

            def add(self, layer):
                self.layers.append(layer)

        map_widget = FakeMap()
        with mock.patch.object(marine_api, "get_marine_data", side_effect=AssertionError("API called")) as marine, \
             mock.patch.object(tide_api, "get_tide_data", side_effect=AssertionError("API called")) as tide, \
             mock.patch.object(wave_watch_api, "get_wave_watch_data", side_effect=AssertionError("API called")) as wave:
            select_feature({"properties": {"id": "one"}}, "attraction", lambda value: session_a.update(value=value))
            select_attraction("two", lambda value: session_b.update(value=value))
            clear_selection(lambda value: session_a.update(value=value))
            sync_map_overlays(map_widget, ["attraction-layer"])
            sync_map_overlays(map_widget, ["buoy-layer"])
            self.assertIsNone(session_a["value"])
            self.assertEqual(session_b["value"], "attraction:two")
            self.assertIs(map_widget.layers[0], map_widget.base)
            self.assertEqual(map_widget.layers[1:], ["buoy-layer"])
            marine.assert_not_called()
            tide.assert_not_called()
            wave.assert_not_called()

    def test_decorative_layers_are_noninteractive_and_map_is_session_local(self):
        for name in ("buffer:1 km", "coast:proxy", "normal:line", "wave-arrow:observed", "distance:selected"):
            self.assertTrue(map_overlays_are_noninteractive(name))
        self.assertFalse(map_overlays_are_noninteractive("attraction:points"))
        decorative = GeoJSON(data={"type": "FeatureCollection", "features": []}, style={"interactive": False})
        self.assertFalse(decorative.style["interactive"])
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        self.assertIn("solara.use_state(None)", source)
        self.assertIn("solara.use_memo(lambda: create_map", source)
        self.assertIn("sync_map_overlays(map_widget, overlays)", source)
        self.assertIn("bind_geojson_click(", source)
        syntax = ast.parse(source)
        geojson_constructors = [
            node for node in ast.walk(syntax)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "GeoJSON"
        ]
        self.assertTrue(geojson_constructors)
        self.assertFalse(any(
            keyword.arg == "on_click"
            for node in geojson_constructors
            for keyword in node.keywords
        ))
        self.assertIn('"interactive": False', source)

    def test_spatial_selectable_layers_are_added_after_decorative_layers(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        spatial_source = source.split("def SpatialAnalysisTab(", 1)[1]
        proxy_points = spatial_source.index('data=coast_points')
        normal_lines = spatial_source.index('data=normal_lines')
        selectable_attractions = spatial_source.index('data=ATTRACTIONS')
        selectable_station = spatial_source.index('data=STATIONS')
        self.assertLess(proxy_points, selectable_attractions)
        self.assertLess(normal_lines, selectable_attractions)
        self.assertLess(selectable_attractions, selectable_station)


if __name__ == "__main__":
    unittest.main(verbosity=2)
