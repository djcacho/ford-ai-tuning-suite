"""
Datalog analyzer for Ford AI Tuning Suite.
Ingests telemetry sample lists or CSV datalog exports, computes per-zone
statistics, detects powertrain anomalies against vehicle safety guardrails,
and produces a structured summary ready for CalibrationContextBuilder.
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


class DatalogAnalyzer:
    """Analyzes Ford Power Stroke / EcoBoost / Coyote telemetry datalogs."""

    DEFAULT_ZONES = (
        ("idle", 0.0, 1000.0),
        ("cruise", 1000.0, 2200.0),
        ("mid_load", 2200.0, 3500.0),
        ("high_load_wot", 3500.0, float("inf")),
    )

    def __init__(self, profile: Optional[Dict[str, Any]] = None) -> None:
        self.profile = profile or {}
        self.guardrails = self.profile.get("ai_safety_guardrails", {})

    @staticmethod
    def load_csv(csv_path: Union[str, Path]) -> List[Dict[str, float]]:
        """Load telemetry samples from a CSV datalog file."""
        samples: List[Dict[str, float]] = []
        path = Path(csv_path)
        with path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.DictReader(fh)
            for row in reader:
                parsed: Dict[str, float] = {}
                for key, raw_val in row.items():
                    if key is None or raw_val is None or raw_val.strip() == "":
                        continue
                    try:
                        parsed[key.strip()] = float(raw_val.strip())
                    except ValueError:
                        continue
                if parsed:
                    samples.append(parsed)
        return samples

    def _classify_zone(self, sample: Dict[str, float]) -> str:
        rpm = float(sample.get("engine_rpm", 0.0))
        for zone_name, low, high in self.DEFAULT_ZONES:
            if low <= rpm < high:
                return zone_name
        return "high_load_wot"

    def _compute_channel_stats(self, samples: List[Dict[str, float]]) -> Dict[str, Dict[str, float]]:
        buckets: Dict[str, List[float]] = {}
        for sample in samples:
            for key, val in sample.items():
                if isinstance(val, (int, float)):
                    buckets.setdefault(key, []).append(float(val))

        stats: Dict[str, Dict[str, float]] = {}
        for channel, values in buckets.items():
            stats[channel] = {
                "min": round(min(values), 3),
                "max": round(max(values), 3),
                "avg": round(sum(values) / len(values), 3),
                "count": len(values),
            }
        return stats

    def _detect_anomalies(self, samples: List[Dict[str, float]]) -> List[Dict[str, Any]]:
        anomalies: List[Dict[str, Any]] = []
        max_egt = float(self.guardrails.get("max_egt_f", 1450.0))
        max_knock = float(self.guardrails.get("max_knock_retard_deg", 3.0))
        max_trans_temp = float(self.guardrails.get("max_trans_temp_f", 230.0))
        max_cat_f = float(self.guardrails.get("max_charge_air_temp_f", 145.0))
        min_lambda_wot = float(self.guardrails.get("min_lambda_wot", 0.78))
        max_rail_psi = float(self.guardrails.get("max_rail_pressure_psi", 36250.0))

        egt_peaks: List[float] = []
        knock_events: List[float] = []
        rail_dev_events: List[float] = []
        boost_dev_events: List[float] = []
        slip_events: List[float] = []
        trans_temp_peaks: List[float] = []
        cat_peaks: List[float] = []
        lean_wot_events: List[float] = []

        for sample in samples:
            rpm = float(sample.get("engine_rpm", 0.0))

            if "egt_pre_turbo" in sample and sample["egt_pre_turbo"] > max_egt:
                egt_peaks.append(float(sample["egt_pre_turbo"]))

            if "knock_retard_cyl1" in sample and abs(sample["knock_retard_cyl1"]) > max_knock:
                knock_events.append(float(sample["knock_retard_cyl1"]))

            if "rail_pressure_actual" in sample and "rail_pressure_desired" in sample:
                desired = float(sample["rail_pressure_desired"])
                actual = float(sample["rail_pressure_actual"])
                if desired > 0 and abs(desired - actual) / desired > 0.12:
                    rail_dev_events.append(round(desired - actual, 1))
            elif "rail_pressure_actual" in sample and sample["rail_pressure_actual"] > max_rail_psi:
                rail_dev_events.append(round(float(sample["rail_pressure_actual"]) - max_rail_psi, 1))

            if "boost_pressure_actual" in sample and "boost_pressure_desired" in sample:
                b_des = float(sample["boost_pressure_desired"])
                b_act = float(sample["boost_pressure_actual"])
                if abs(b_des - b_act) > 4.0:
                    boost_dev_events.append(round(b_act - b_des, 2))

            if "engine_rpm" in sample and "turbine_speed" in sample and rpm >= 1500:
                slip = abs(float(sample["engine_rpm"]) - float(sample["turbine_speed"]))
                if slip > 180.0:
                    slip_events.append(round(slip, 1))
            elif "converter_slip_rpm" in sample and sample["converter_slip_rpm"] > 150.0:
                slip_events.append(float(sample["converter_slip_rpm"]))

            if "trans_fluid_temp" in sample and sample["trans_fluid_temp"] > max_trans_temp:
                trans_temp_peaks.append(float(sample["trans_fluid_temp"]))

            if "charge_air_temp" in sample and sample["charge_air_temp"] > max_cat_f:
                cat_peaks.append(float(sample["charge_air_temp"]))

            if "lambda_bank1" in sample and rpm >= 3500 and sample["lambda_bank1"] > max(min_lambda_wot + 0.15, 0.95):
                lean_wot_events.append(float(sample["lambda_bank1"]))

        if egt_peaks:
            anomalies.append({
                "type": "egt_peak",
                "severity": "critical",
                "count": len(egt_peaks),
                "max_observed": max(egt_peaks),
                "limit": max_egt,
                "message": f"EGT exceeded {max_egt} F ({len(egt_peaks)} samples, peak {max(egt_peaks):.1f} F)",
            })
        if knock_events:
            anomalies.append({
                "type": "knock_retard",
                "severity": "high",
                "count": len(knock_events),
                "max_observed": max(knock_events, key=abs),
                "limit": max_knock,
                "message": f"Knock retard exceeded {max_knock} deg ({len(knock_events)} samples)",
            })
        if rail_dev_events:
            anomalies.append({
                "type": "rail_pressure_deviation",
                "severity": "high",
                "count": len(rail_dev_events),
                "max_deviation_psi": max(rail_dev_events, key=abs),
                "message": f"Rail pressure deviation >12% or over-limit ({len(rail_dev_events)} samples)",
            })
        if boost_dev_events:
            anomalies.append({
                "type": "boost_deviation",
                "severity": "medium",
                "count": len(boost_dev_events),
                "max_deviation_psi": max(boost_dev_events, key=abs),
                "message": f"Boost pressure deviation >4.0 psi ({len(boost_dev_events)} samples)",
            })
        if slip_events:
            anomalies.append({
                "type": "torque_converter_slip",
                "severity": "high",
                "count": len(slip_events),
                "max_slip_rpm": max(slip_events),
                "message": f"Torque converter slip detected ({len(slip_events)} samples, max {max(slip_events):.0f} RPM)",
            })
        if trans_temp_peaks:
            anomalies.append({
                "type": "trans_overtemp",
                "severity": "high",
                "count": len(trans_temp_peaks),
                "max_observed": max(trans_temp_peaks),
                "limit": max_trans_temp,
                "message": f"Transmission temp exceeded {max_trans_temp} F ({len(trans_temp_peaks)} samples)",
            })
        if cat_peaks:
            anomalies.append({
                "type": "charge_air_overtemp",
                "severity": "medium",
                "count": len(cat_peaks),
                "max_observed": max(cat_peaks),
                "limit": max_cat_f,
                "message": f"Charge air temp exceeded {max_cat_f} F ({len(cat_peaks)} samples)",
            })
        if lean_wot_events:
            anomalies.append({
                "type": "lean_wot_lambda",
                "severity": "critical",
                "count": len(lean_wot_events),
                "max_observed": max(lean_wot_events),
                "message": f"Lean lambda under high RPM/WOT ({len(lean_wot_events)} samples)",
            })

        return anomalies

    def analyze(self, data: Union[List[Dict[str, float]], str, Path]) -> Dict[str, Any]:
        """
        Analyze a list of telemetry dicts or a CSV file path.
        Returns a structured summary including zone stats, anomalies,
        and a flat telemetry dict ready for CalibrationContextBuilder.build_ai_prompt().
        """
        if isinstance(data, (str, Path)):
            samples = self.load_csv(data)
        else:
            samples = data

        if not samples:
            return {
                "sample_count": 0,
                "overall_stats": {},
                "zone_stats": {},
                "anomalies": [],
                "prompt_telemetry": {},
            }

        zone_buckets: Dict[str, List[Dict[str, float]]] = {}
        for sample in samples:
            zone = self._classify_zone(sample)
            zone_buckets.setdefault(zone, []).append(sample)

        overall_stats = self._compute_channel_stats(samples)
        zone_stats = {
            zone: {
                "sample_count": len(z_samples),
                "channels": self._compute_channel_stats(z_samples),
            }
            for zone, z_samples in zone_buckets.items()
        }
        anomalies = self._detect_anomalies(samples)

        prompt_telemetry: Dict[str, float] = {
            channel: vals["max"] for channel, vals in overall_stats.items()
        }

        return {
            "sample_count": len(samples),
            "overall_stats": overall_stats,
            "zone_stats": zone_stats,
            "anomalies": anomalies,
            "prompt_telemetry": prompt_telemetry,
        }
