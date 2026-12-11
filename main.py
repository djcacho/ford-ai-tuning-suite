"""Entry point for Ford AI Tuning Suite session initialization."""

import sys
from core.discovery import FordAutoDiscovery
from core.uds_client import FordUDSClient


def initialize_session(channel: str = "can0") -> None:
    """Initialize CAN-FD UDS session, discover vehicle, and load guardrails."""
    print(f"[INFO] Initializing Ford AI Tuning Suite on interface '{channel}'...")
    uds_client = FordUDSClient(channel=channel)
    uds_client.connect()

    discovery = FordAutoDiscovery(uds_client=uds_client, profiles_dir="profiles")
    vehicle_info = discovery.discover()

    print(f"[INFO] Detected VIN: {vehicle_info['vin'] or 'N/A'}")
    print(f"[INFO] Detected Strategy: {vehicle_info['strategy'] or 'N/A'}")

    profile = vehicle_info.get("profile")
    if not profile:
        print("[WARN] No matching vehicle profile found. Exiting safely.")
        sys.exit(1)

    meta = profile.get("metadata", {})
    guardrails = profile.get("ai_safety_guardrails", {})
    print(f"[INFO] Loaded profile: {meta.get('make')} {meta.get('model')} ({meta.get('engine')})")
    print(f"[INFO] AI Safety Guardrails active (read_only={guardrails.get('read_only_default', True)})")


if __name__ == "__main__":
    initialize_session()
