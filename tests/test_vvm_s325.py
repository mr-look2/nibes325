"""VVM S325/F2050 Modbus mapping through discovery, telemetry and history.

Register names follow yozik04/nibe's vvms320_vvms325.json. Values are
already scaled by Home Assistant; NibePilot must not scale them again.
"""
import asyncio
import copy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "nibepilot"))

from backend.config_store import DEFAULT_CONFIG, ConfigStore
from backend.entity_specs import resolve_mapping_profile, validate_write_target
from backend.ha_client import HomeAssistantClient
from backend.history_store import HistoryStore
from backend.engine.safety_validator import SafetyValidator


READINGS = {
    "outdoor_temp": ("current_outdoor_temperature_bt1_30002", "°C", "-3.5"),
    "supply_temp_s1": ("supply_line_bt2_30006", "°C", "36.2"),
    "return_temp": ("return_line_bt3_30008", "°C", "30.4"),
    "hotwater_top": ("hot_water_top_bt7_30009", "°C", "51.2"),
    "hotwater_charging": ("hot_water_charging_bt6_30010", "°C", "47.5"),
    "calc_supply_s1": ("calculated_supply_climate_system_1_31018", "°C", "36.0"),
    "compressor_freq": ("current_compressor_frequency_eb101_31804", "Hz", "48.0"),
    "supply_pump_speed": ("heating_medium_pump_speed_gp1_31637", "%", "65"),
    "heater_power": ("power_internal_additional_heat_31028", "kW", "0.0"),
    "degree_minutes": ("degree_minutes_40012", "DM", "-145.5"),
}


def entity(domain, name, unit, value):
    return {
        "entity_id": f"{domain}.nibe_vvm_s325_{name}",
        "domain": domain, "friendly_name": name.replace("_", " "),
        "unit": unit, "state": value,
        "attributes": {"unit_of_measurement": unit},
    }


def config():
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["pump_profile"].update(model_id="f2050_vvm_s", pump_series="s_series",
                               connection_type="modbus_tcp", pump_type="air_water",
                               compressor_type="inverter", climate_systems=1)
    return cfg


class VvmS325Tests(unittest.TestCase):
    def control_fixture(self):
        cfg = config()
        cfg["operation_mode"] = "active"
        client = HomeAssistantClient()
        client.token = "test"
        client.base_url = "http://mock-ha/api"
        states = {
            "curve_offset_s1": entity("number", "heating_offset_climate_system_1_40031", "", "0"),
            "degree_minutes_write": entity("number", "degree_minutes_40012", "DM", "-145"),
            "hotwater_demand_mode": entity("select", "hot_water_demand_mode_40057", "", "Medium"),
            "heat_curve_write_s1": entity("number", "heating_curve_climate_system_1_40027", "", "7"),
            "stop_heating_write": entity("number", "stop_temperature_for_heating_40185", "°C", "17"),
        }
        states["curve_offset_s1"]["attributes"].update(min=-10, max=10, step=1)
        states["degree_minutes_write"]["attributes"].update(min=-3000, max=3000, step=0.1)
        states["hotwater_demand_mode"]["attributes"]["options"] = ["Small", "Medium", "Large", "Smart Control"]
        for key, st in states.items():
            cfg["entities"][key] = st["entity_id"]
            client._last_states_cache[st["entity_id"]] = st
        calls = []

        async def http(method, path, payload=None):
            calls.append((method, path, payload))
            return []

        async def fetch(eid):
            return eid, client._last_states_cache.get(eid), None

        client._http = http
        client._fetch_single_entity = fetch
        return cfg, client, calls

    def test_s325_active_control_and_noop_repeat(self):
        async def run():
            cfg, client, calls = self.control_fixture()
            evaluation = {"combined": {"auto_heating_enabled": True, "offset_s1": 2,
                                       "dm_override": -100},
                          "hotwater": {"enabled": True, "demand_mode": "luxury"}}
            await client.apply_controls(cfg, evaluation)
            self.assertEqual(calls, [
                ("POST", "/services/number/set_value", {"entity_id": cfg["entities"]["curve_offset_s1"], "value": 2}),
                ("POST", "/services/number/set_value", {"entity_id": cfg["entities"]["degree_minutes_write"], "value": -100}),
                ("POST", "/services/select/select_option", {"entity_id": cfg["entities"]["hotwater_demand_mode"], "option": "Large"}),
            ])
            calls.clear()
            await client.apply_controls(cfg, evaluation)
            self.assertEqual(calls, [], "unchanged targets must not be written again")
            # S-series has no NibeGW hot-water-period write: blocked demand
            # falls back to Small rather than claiming to stop charging.
            evaluation["hotwater"]["demand_mode"] = "blocked"
            await client.apply_controls(cfg, evaluation)
            self.assertEqual(calls[-1][2]["option"], "Small")

        asyncio.run(run())

    def test_s325_simulation_and_single_writer_block_controls(self):
        async def run():
            for mode, external in (("simulation", False), ("paused", False), ("active", True)):
                cfg, client, calls = self.control_fixture()
                cfg["operation_mode"] = mode
                cfg["safety"]["external_controller_active"] = external
                result = await client.apply_controls(cfg, {"combined": {"auto_heating_enabled": True, "offset_s1": 2}})
                self.assertEqual(result, [])
                self.assertEqual(calls, [])

        asyncio.run(run())

    def test_s325_alarm_stale_interval_and_step_guards(self):
        cfg, _, _ = self.control_fixture()
        cfg["safety"]["max_offset_change_per_write"] = 1
        cfg["entities"]["outdoor_temp"] = "sensor.nibe_bt1_30002"
        evaluation = {"combined": {"auto_heating_enabled": True, "offset_s1": 5}}
        healthy = {"alarm_active": False, "alarm_unknown": False, "current_offset_s1": 0}

        def validate(telemetry, last=0):
            return SafetyValidator.validate_cycle_writes(cfg, telemetry, evaluation,
                                                         now_ts=10000, last_write_ts=last)

        ok, _, _, overrides = validate(healthy)
        self.assertTrue(ok)
        self.assertEqual(overrides["offset_s1"], 1)
        for flags in ({"alarm_active": True}, {"alarm_unknown": True},
                      {"_stale_entities": ["sensor.nibe_bt1_30002 (saknas)"]}):
            self.assertFalse(validate({**healthy, **flags})[0], flags)
        self.assertFalse(validate(healthy, last=9990)[0], "write interval")
        self.assertFalse(validate({**healthy, "current_offset_s1": None})[0], "unknown current offset")

    def test_s325_backup_and_restore_exact_values(self):
        async def run():
            cfg, client, calls = self.control_fixture()
            snap = await client.capture_pump_backup_snapshot(cfg)
            self.assertEqual(snap["base_offset_s1"], 0)
            self.assertEqual(snap["heat_curve_s1"], 7)
            self.assertEqual(snap["hotwater_demand_mode"], "Medium")
            self.assertEqual(snap["stop_heating_outdoor_c"], 17)
            cfg["pump_backup_snapshot"] = snap
            for key, val in (("curve_offset_s1", "2"), ("heat_curve_write_s1", "8"),
                             ("hotwater_demand_mode", "Large"), ("stop_heating_write", "20")):
                client._last_states_cache[cfg["entities"][key]]["state"] = val
            healthy = {"alarm_active": False, "alarm_unknown": False}
            actions = await client.restore_safe_defaults(cfg, require_active=True, telemetry=healthy)
            self.assertEqual(len(actions), 4)
            self.assertEqual(client.restore_failures, [])
            expected = {"curve_offset_s1": "0.0", "heat_curve_write_s1": "7.0",
                        "hotwater_demand_mode": "Medium", "stop_heating_write": "17.0"}
            for key, value in expected.items():
                self.assertEqual(client._last_states_cache[cfg["entities"][key]]["state"], value)
            calls.clear()
            self.assertEqual(await client.restore_safe_defaults(cfg, require_active=True,
                             telemetry={"alarm_active": True}), [])
            self.assertEqual(calls, [])

        asyncio.run(run())

    def test_discovery_telemetry_and_chart_history(self):
        async def run():
            cfg = config()
            client = HomeAssistantClient()
            client.token = "test"
            client.base_url = "http://mock-ha/api"
            catalog = [entity("number" if key == "degree_minutes" else "sensor", *reading)
                       for key, reading in READINGS.items()]
            # Plausible but wrong sensors must not consume the real BT2/BT3/BT7.
            catalog[:0] = [
                entity("sensor", "supply_line_ep21_bt2_30005", "°C", "22"),
                entity("sensor", "outdoor_temperature_eb101_bt28_31622", "°C", "-5"),
            ]
            result = await client.auto_discover(connection_type="auto", pump_series="s_series",
                                                 model_id="f2050_vvm_s", entities=catalog)
            self.assertEqual(result["detected_connection"], "modbus_tcp")
            matched = result["matched_entities"]
            for key, (name, _, _) in READINGS.items():
                domain = "number" if key == "degree_minutes" else "sensor"
                self.assertEqual(matched.get(key), f"{domain}.nibe_vvm_s325_{name}", key)
            cfg["entities"].update(matched)
            states = {e["entity_id"]: e for e in catalog}

            async def fetch(eid):
                return eid, states[eid], None

            client._fetch_single_entity = fetch
            tel, _ = await client.read_telemetry(cfg)
            self.assertFalse(tel.get("_unverified_entities"), tel.get("_unverified_entities"))
            for key, (_, _, val) in READINGS.items():
                self.assertEqual(tel[key], float(val), key)
            with tempfile.TemporaryDirectory() as tmp:
                history = HistoryStore(data_dir=tmp)
                for _ in range(2):
                    history.record_sample(tel, {}, min_interval_sec=0)
                rows = history.get_history(hours=24)
                self.assertEqual(len(rows), 2)
                for row in rows:
                    for key in ("supply_temp_s1", "return_temp", "calc_supply_s1", "degree_minutes"):
                        self.assertEqual(row[key], tel[key], key)

        asyncio.run(run())

    def test_write_addresses_and_climate_system_validation(self):
        cfg = config()
        cfg["pump_profile"]["climate_systems"] = 2
        profile = resolve_mapping_profile(cfg)
        for key, reg, name in (
            ("curve_offset_s1", "40031", "heating_offset"),
            ("heat_curve_write_s1", "40027", "heating_curve"),
            ("degree_minutes_write", "40012", "degree_minutes"),
            ("degree_minutes_write", "40019", "degree_minutes"),
        ):
            obj = entity("number", f"{name}_{reg}", "DM" if "degree" in key else "", "0")
            self.assertTrue(validate_write_target(key, obj, profile)[0], key)
        for key, reg in (("curve_offset_s1", "40030"), ("heat_curve_write_s1", "40026"),
                         ("degree_minutes_write", "40021")):
            obj = entity("number", f"heating_offset_{reg}", "", "0")
            self.assertFalse(validate_write_target(key, obj, profile)[0], key)
        wrong_system = entity("number", "heating_offset_climate_system_2_40031", "", "0")
        self.assertFalse(validate_write_target("curve_offset_s1", wrong_system, profile)[0])

    def test_configuration_keeps_real_s325_mappings(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = ConfigStore(data_dir=tmp)
            cfg = config()
            cfg["entities"].update({k: f"sensor.nibe_vvm_s325_{v[0]}" for k, v in READINGS.items()})
            store.update(cfg)
            loaded = ConfigStore(data_dir=tmp).get()
            for key in ("supply_temp_s1", "return_temp", "hotwater_top", "calc_supply_s1"):
                self.assertEqual(loaded["entities"][key], cfg["entities"][key])


if __name__ == "__main__":
    unittest.main()
