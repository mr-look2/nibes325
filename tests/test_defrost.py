"""Read-only defrost integration and gap-aware, persistent observation history."""
import asyncio
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nibepilot"))

from backend.config_store import DEFAULT_CONFIG, ConfigStore
from backend.defrost_store import DefrostStore, parse_defrost_state, parse_defrost_minutes
from backend.entity_specs import entity_key_active, resolve_mapping_profile, validate_write_target
from backend.ha_client import HomeAssistantClient
from backend.main import NibePilotApp


class DefrostTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "defrost.db"
        self.store = DefrostStore(self.path)

    def test_complete_cycle_active_passive_and_restart(self):
        self.store.observe("pump", "off", now_ts=1000)
        result = self.store.observe("pump", "active", now_ts=1030)
        self.assertEqual(result["started_at"], 1030)
        self.store.observe("pump", "passive", now_ts=1090)
        self.store = DefrostStore(self.path)
        result = self.store.observe("pump", "off", next_minutes=40, now_ts=1150)
        self.assertEqual(result["last_started_at"], 1030)
        self.assertEqual(result["last_finished_at"], 1150)
        self.assertEqual(result["last_duration_seconds"], 120)
        self.assertTrue(result["last_complete"])
        self.assertEqual(result["next_minutes"], 40)
        result = DefrostStore(self.path).observe("pump", "off", now_ts=1180)
        self.assertEqual(result["last_duration_seconds"], 120)

    def test_first_seen_during_defrost_never_invents_start(self):
        result = self.store.observe("pump", "active", next_minutes=0, now_ts=1000)
        self.assertIsNone(result["started_at"])
        self.assertIsNone(result["next_minutes"])
        result = self.store.observe("pump", "off", now_ts=1090)
        self.assertFalse(result["last_complete"])
        self.assertIsNone(result["last_duration_seconds"])
        self.assertEqual(result["last_finished_at"], 1090)

    def test_unknown_does_not_end_cycle_or_invent_duration(self):
        self.store.observe("pump", "off", now_ts=1000)
        self.store.observe("pump", "active", now_ts=1030)
        result = self.store.observe("pump", None, now_ts=1060)
        self.assertIsNone(result["last_finished_at"])
        result = self.store.observe("pump", "off", now_ts=1090)
        self.assertFalse(result["last_complete"])
        self.assertIsNone(result["last_finished_at"])
        self.assertIsNone(result["last_duration_seconds"])
        # A subsequent fully observed cycle recovers automatically.
        self.store.observe("pump", "active", now_ts=1120)
        result = self.store.observe("pump", "off", now_ts=1180)
        self.assertEqual(result["last_duration_seconds"], 60)

    def test_long_gap_clock_rollback_and_source_changes(self):
        for end in (2000, 900):
            source = str(end)
            self.store.observe(source, "off", now_ts=1000)
            self.store.observe(source, "active", now_ts=1030)
            result = self.store.observe(source, "off", now_ts=end)
            self.assertIsNone(result["last_duration_seconds"])
        result = self.store.observe("another_sensor", "off", now_ts=3000)
        self.assertIsNone(result["last_finished_at"])
        self.assertIsNone(result["last_complete"])

    def test_state_and_timer_parsing(self):
        for raw, expected in (("Off", "off"), ("0", "off"), ("Active", "active"),
                              ("Passive", "passive"), ("2", "passive"), (True, "active")):
            self.assertEqual(parse_defrost_state(raw), expected)
        for raw in (None, "unavailable", "unknown", "3", "NaN", "requested"):
            self.assertIsNone(parse_defrost_state(raw))
        self.assertEqual(parse_defrost_minutes("180", "s"), 3)
        self.assertIsNone(parse_defrost_minutes(65535 * 60, "s"))
        self.assertEqual(parse_defrost_minutes("30", "min"), 30)
        for raw in ("unavailable", "nan", "inf", "-1", "65535", True):
            self.assertIsNone(parse_defrost_minutes(raw))
        self.assertIsNone(parse_defrost_minutes("30", "°C"))

    def fixture(self):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["pump_profile"].update(model_id="f2050_vvm_s", pump_series="s_series",
                                   connection_type="modbus_tcp", pump_type="air_water")
        status = {"entity_id": "sensor.nibe_defrosting_eb101_31806", "domain": "sensor",
                  "friendly_name": "Defrosting (EB101)", "state": "Active", "unit": "", "attributes": {}}
        timer = {"entity_id": "sensor.nibe_time_to_defrosting_eb101_30408", "domain": "sensor",
                 "friendly_name": "Time to defrosting (EB101)", "state": "45", "unit": "min",
                 "attributes": {"unit_of_measurement": "min"}}
        cfg["entities"].update(defrost_state=status["entity_id"], defrost_next_minutes=timer["entity_id"])
        client = HomeAssistantClient()
        client.token = "test"
        client.base_url = "http://mock-ha/api"
        by_id = {e["entity_id"]: e for e in (status, timer)}

        async def fetch(eid):
            return eid, by_id.get(eid), None

        client._fetch_single_entity = fetch
        return cfg, client, status, timer

    def test_discovery_live_reads_unknowns_and_read_only(self):
        async def run():
            cfg, client, status, timer = self.fixture()
            wrong = {**status, "entity_id": "sensor.nibe_defrosting_s135_30367", "friendly_name": "Defrosting (S135)"}
            requested = {**status, "entity_id": "number.nibe_defrost_requested_eb101_45369", "domain": "number"}
            result = await client.auto_discover(connection_type="modbus_tcp", model_id="f2050_vvm_s",
                                                 entities=[wrong, requested, timer, status])
            for key in ("defrost_state", "defrost_next_minutes"):
                self.assertEqual(result["matched_entities"][key], cfg["entities"][key])
                self.assertFalse(validate_write_target(key, status, resolve_mapping_profile(cfg))[0])
            tel, _ = await client.read_telemetry(cfg)
            self.assertEqual(tel["defrost_state"], "active")
            self.assertEqual(tel["defrost_next_minutes"], 45)
            status["state"] = "unavailable"
            timer["state"] = "65535"
            tel, _ = await client.read_telemetry(cfg)
            self.assertIsNone(tel["defrost_state"])
            self.assertIsNone(tel["defrost_next_minutes"])
            timer["state"] = "180"
            timer["attributes"]["unit_of_measurement"] = "s"
            tel, _ = await client.read_telemetry(cfg)
            self.assertEqual(tel["defrost_next_minutes"], 3)

        asyncio.run(run())

    def test_configuration_round_trip_and_ground_gate(self):
        cfg, _, _, _ = self.fixture()
        store = ConfigStore(data_dir=self.tmp.name)
        store.update(cfg)
        loaded = ConfigStore(data_dir=self.tmp.name).get()
        self.assertEqual(loaded["entities"]["defrost_state"], cfg["entities"]["defrost_state"])
        self.assertFalse(entity_key_active("defrost_state", {"pump_type": "ground"}))
        self.assertFalse(entity_key_active("defrost_next_minutes", {"pump_type": "exhaust"}))

    def test_application_exposes_observations_and_storage_failure_isolated(self):
        async def run():
            cfg, client, status, _ = self.fixture()
            app = NibePilotApp(data_dir=self.tmp.name)
            app.config_store.update(cfg)
            app.ha = client
            app.weather_provider.get_forecast = AsyncMock(return_value=[])
            app.price_provider.get_prices = AsyncMock(return_value=[])
            app.ha.publish_status_sensors = AsyncMock(return_value=None)
            # Nothing in this test may access a network or write to HA.
            async def no_write(*args, **kwargs):
                raise AssertionError("unexpected HA write/network access")
            app.ha._http = no_write
            await app.run_cycle()
            self.assertEqual(app.latest_telemetry["defrost"]["state"], "active")
            self.assertIsNone(app.latest_telemetry["defrost"]["last_duration_seconds"])
            snapshot = await app.get_live_state_readonly()
            self.assertEqual(snapshot["telemetry"]["defrost"]["state"], "active")
            with patch.object(app.defrost_store, "observe", side_effect=OSError("disk error")):
                await app.run_cycle()
            self.assertTrue(app.latest_telemetry["defrost"]["storage_error"])
            self.assertIn("combined", app.latest_evaluation)

        asyncio.run(run())


if __name__ == "__main__":
    unittest.main()
