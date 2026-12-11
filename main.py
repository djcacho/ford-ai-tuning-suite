"""Entry point for Ford AI Tuning Suite."""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from ai_engine.context_builder import CalibrationContextBuilder
from ai_engine.log_analyzer import DatalogAnalyzer
from core.discovery import FordAutoDiscovery
from core.transport import FordCANTransport
from core.uds_client import FordUDSClient
from tests.mock_ecu_md1 import MockFordMD1Simulator


DEFAULT_NETWORK_CONFIG: Dict[str, Any] = {
    "protocol": "CAN_FD",
    "nominal_bitrate_kbps": 500,
    "data_bitrate_kbps": 2000,
    "modules": {
        "ECM": {"tx_id": "0x7E0", "rx_id": "0x7E8"},
        "TCM": {"tx_id": "0x7E1", "rx_id": "0x7E9"},
    },
}


def collect_live_samples(
    uds_client: FordUDSClient,
    profile: Dict[str, Any],
    num_samples: int = 10,
    interval_sec: float = 0.15,
) -> List[Dict[str, float]]:
    """Poll configured PIDs from ECM/TCM over UDS 0x22."""
    modules = profile.get("network", {}).get("modules", DEFAULT_NETWORK_CONFIG["modules"])
    pids = profile.get("pids", {})
    samples: List[Dict[str, float]] = []

    for _ in range(num_samples):
        sample: Dict[str, float] = {}
        for pid_name, pid_cfg in pids.items():
            mod_name = pid_cfg.get("module", "ECM")
            mod_cfg = modules.get(mod_name, modules.get("ECM", {}))
            tx_id = int(mod_cfg.get("tx_id", "0x7E0"), 16)
            rx_id = int(mod_cfg.get("rx_id", "0x7E8"), 16)
            val = uds_client.read_pid(pid_cfg, tx_id=tx_id, rx_id=rx_id)
            if val is not None:
                sample[pid_name] = float(val)
        if sample:
            samples.append(sample)
        time.sleep(interval_sec)

    return samples


def format_full_prompt(
    base_prompt: str,
    analysis: Dict[str, Any],
    vin: Optional[str],
    strategy: Optional[str],
) -> str:
    """Attach VIN, strategy, zone stats, and detected anomalies to the AI prompt."""
    lines = [
        base_prompt.rstrip(),
        "",
        "## Session Metadata",
        f"- VIN: {vin or 'N/A'}",
        f"- ECU Strategy: {strategy or 'N/A'}",
        f"- Samples Analyzed: {analysis.get('sample_count', 0)}",
        "",
        "## Detected Anomalies",
    ]
    anomalies = analysis.get("anomalies", [])
    if not anomalies:
        lines.append("- None detected within configured safety guardrails.")
    else:
        for item in anomalies:
            lines.append(f"- [{item.get('severity', 'info').upper()}] {item.get('message', '')}")

    lines.append("")
    lines.append("## Zone Summary (JSON)")
    lines.append("```json")
    lines.append(json.dumps(analysis.get("zone_stats", {}), indent=2))
    lines.append("```")
    return "\n".join(lines)


def run_suite(args: argparse.Namespace) -> int:
    simulator: Optional[MockFordMD1Simulator] = None
    transport: Optional[FordCANTransport] = None

    try:
        interface = "virtual" if args.simulate else args.interface
        channel = "ford_virtual_can" if args.simulate and args.channel == "can0" else args.channel

        if args.simulate:
            print(f"[SIM] Starting MockFordMD1Simulator on virtual channel '{channel}'...")
            simulator = MockFordMD1Simulator(channel=channel, interface="virtual")
            simulator.start()
            time.sleep(0.1)

        print(f"[INFO] Connecting FordCANTransport ({interface}:{channel})...")
        transport = FordCANTransport(
            network_cfg=DEFAULT_NETWORK_CONFIG,
            interface=interface,
            channel=channel,
        )
        transport.connect()

        uds_client = FordUDSClient(transport)
        vin = uds_client.read_vin()
        strategy = uds_client.read_strategy()
        print(f"[INFO] Detected VIN: {vin or 'N/A'}")
        print(f"[INFO] Detected Strategy: {strategy or 'N/A'}")

        discovery = FordAutoDiscovery(profiles_dir=args.profiles_dir)
        profile = discovery.match_by_vin(vin) if vin else None
        if not profile:
            print("[ERROR] No matching vehicle profile found for detected VIN.")
            return 1

        vehicle = profile.get("vehicle", {})
        print(
            f"[INFO] Loaded Profile: {vehicle.get('make', '')} {vehicle.get('model', '')} "
            f"{vehicle.get('engine', '')} ({vehicle.get('ecu', '')})"
        )

        analyzer = DatalogAnalyzer(profile)
        if args.csv:
            print(f"[INFO] Analyzing CSV datalog: {args.csv}")
            analysis = analyzer.analyze(args.csv)
        else:
            print(f"[INFO] Collecting {args.samples} live telemetry samples...")
            samples = collect_live_samples(uds_client, profile, num_samples=args.samples)
            analysis = analyzer.analyze(samples)

        print(
            f"[INFO] Analyzed {analysis['sample_count']} samples | "
            f"Anomalies detected: {len(analysis['anomalies'])}"
        )

        builder = CalibrationContextBuilder(profile)
        base_prompt = builder.build_ai_prompt(
            telemetry=analysis["prompt_telemetry"],
            calibration_goal=args.goal,
        )
        full_prompt = format_full_prompt(base_prompt, analysis, vin, strategy)

        if args.export_prompt:
            out_path = Path(args.export_prompt)
            out_path.write_text(full_prompt, encoding="utf-8")
            print(f"[INFO] Calibration prompt exported to: {out_path}")
        else:
            print("\n" + "=" * 60)
            print(full_prompt)
            print("=" * 60)

        return 0
    finally:
        if transport is not None:
            transport.disconnect()
        if simulator is not None:
            simulator.stop()


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ford AI Tuning Suite CLI")
    parser.add_argument("--simulate", action="store_true", help="Run against MockFordMD1Simulator virtual CAN bus")
    parser.add_argument("--interface", default="socketcan", help="python-can interface (default: socketcan)")
    parser.add_argument("--channel", default="can0", help="CAN channel name (default: can0)")
    parser.add_argument("--profiles-dir", default="profiles", help="Path to vehicle profiles directory")
    parser.add_argument("--samples", type=int, default=8, help="Number of live UDS telemetry samples to collect")
    parser.add_argument("--csv", default=None, help="Optional CSV datalog path to analyze instead of live polling")
    parser.add_argument(
        "--goal",
        default="Optimize towing torque and throttle response while keeping EGT and rail pressure within safe limits.",
        help="Calibration goal for the AI tuning agent",
    )
    parser.add_argument("--export-prompt", default=None, help="Optional output file path for the generated AI prompt")
    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.exit(run_suite(parse_args()))
