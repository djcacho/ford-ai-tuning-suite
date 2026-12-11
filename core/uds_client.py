"""UDS (ISO 14229) client for Ford CAN-FD modules."""

from typing import Any, Dict, Optional


class FordUDSClient:
    """Handles UDS ReadDataByIdentifier (0x22) requests and PID decoding."""

    SERVICE_READ_DID = 0x22
    POSITIVE_RESPONSE_OFFSET = 0x40

    def __init__(
        self,
        tx_id: int = 0x7E0,
        rx_id: int = 0x7E8,
        channel: str = "can0",
        bitrate: int = 500000,
        data_bitrate: int = 2000000,
    ) -> None:
        self.tx_id = tx_id
        self.rx_id = rx_id
        self.channel = channel
        self.bitrate = bitrate
        self.data_bitrate = data_bitrate
        self._bus: Optional[Any] = None

    def connect(self) -> None:
        """Initialize CAN-FD / ISO-TP transport connection."""
        # Placeholder for python-can & can-isotp stack initialization
        self._bus = {
            "channel": self.channel,
            "tx_id": hex(self.tx_id),
            "rx_id": hex(self.rx_id),
        }

    def read_did(self, did: int) -> bytes:
        """Send UDS Service 0x22 request for a 2-byte DID and return payload bytes."""
        if self._bus is None:
            raise RuntimeError("UDS client is not connected. Call connect() first.")

        request = bytes([self.SERVICE_READ_DID, (did >> 8) & 0xFF, did & 0xFF])
        _ = request  # Sent over ISO-TP transport
        # Simulated empty response payload for base scaffold
        return b"\x00\x00"

    def decode_pid(self, raw_bytes: bytes, pid_config: Dict[str, Any]) -> float:
        """Decode raw UDS DID bytes into engineering units using profile scaling."""
        raw_value = int.from_bytes(raw_bytes, byteorder="big", signed=False)
        scale = float(pid_config.get("scale", 1.0))
        offset = float(pid_config.get("offset", 0.0))
        return round(raw_value * scale + offset, 3)

    def read_pid(self, pid_config: Dict[str, Any]) -> float:
        """Read and decode a configured PID dictionary from a vehicle profile."""
        did_str = pid_config["did"]
        did = int(did_str, 16) if isinstance(did_str, str) else int(did_str)
        raw_bytes = self.read_did(did)
        expected_len = int(pid_config.get("bytes", len(raw_bytes)))
        return self.decode_pid(raw_bytes[:expected_len], pid_config)
