"""Auto-discovery module for Ford ECUs using UDS identification DIDs."""

from pathlib import Path
from typing import Any, Dict, Optional
import json

from core.uds_client import FordUDSClient


class FordAutoDiscovery:
    """Discovers Ford vehicle identity (VIN) and ECU calibration strategy."""

    DID_VIN = 0xF190
    DID_STRATEGY = 0xF188

    def __init__(self, uds_client: FordUDSClient, profiles_dir: str = "profiles") -> None:
        self.uds_client = uds_client
        self.profiles_dir = Path(profiles_dir)

    def read_vin(self) -> str:
        """Read 17-character Vehicle Identification Number (DID 0xF190)."""
        raw = self.uds_client.read_did(self.DID_VIN)
        return raw.decode("ascii", errors="ignore").strip("\x00 ")

    def read_strategy(self) -> str:
        """Read ECU calibration strategy string (DID 0xF188)."""
        raw = self.uds_client.read_did(self.DID_STRATEGY)
        return raw.decode("ascii", errors="ignore").strip("\x00 ")

    def discover(self) -> Dict[str, Any]:
        """Query VIN and strategy, and match a local vehicle profile if available."""
        vin = self.read_vin()
        strategy = self.read_strategy()
        profile = self._match_profile(vin, strategy)
        return {
            "vin": vin,
            "strategy": strategy,
            "profile": profile,
        }

    def _match_profile(self, vin: str, strategy: str) -> Optional[Dict[str, Any]]:
        """Locate a matching JSON profile under profiles_dir."""
        if not self.profiles_dir.exists():
            return None
        for profile_path in self.profiles_dir.rglob("*.json"):
            with profile_path.open("r", encoding="utf-8") as fh:
                data = json.load(fh)
            if "6.7L" in data.get("metadata", {}).get("engine", "") and (
                "1FT" in vin or "1FD" in vin or strategy
            ):
                return data
        return None
