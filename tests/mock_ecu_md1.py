"""
Virtual CAN-FD ECU Simulator for Ford 6.7L Power Stroke (Bosch MD1CS006).
Responds to UDS 0x22 (ReadDataByIdentifier) frames over python-can 'virtual'
bus so the full tuning suite can be tested on a desktop without a truck.
"""

from __future__ import annotations

import math
import threading
import time
from typing import Dict, Optional

import can


class MockFordMD1Simulator:
    """Simulates ECM (0x7E0/0x7E8) and TCM (0x7E1/0x7E9) UDS 0x22 responses."""

    VIN = "1FT7W2BT5SED12345"
    STRATEGY = "PC3A-14C204-BXC"

    def __init__(
        self,
        channel: str = "ford_virtual_can",
        interface: str = "virtual",
        fd: bool = True,
    ) -> None:
        self.channel = channel
        self.interface = interface
        self.fd = fd
        self._bus: Optional[can.BusABC] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._start_time = time.monotonic()

    def _encode_ascii_did(self, did: int, text: str) -> bytes:
        raw = text.encode("ascii")
        total_len = 3 + len(raw)
        frame = bytearray([total_len, 0x62, (did >> 8) & 0xFF, did & 0xFF]) + raw
        # Pad to standard CAN-FD DLC (24 or 32 bytes)
        target_len = 24 if len(frame) <= 24 else 32
        frame.extend(b"\x00" * (target_len - len(frame)))
        return bytes(frame)

    def _encode_u16_did(self, did: int, raw_value: int) -> bytes:
        raw_value = max(0, min(0xFFFF, int(raw_value)))
        return bytes([
            0x05,
            0x62,
            (did >> 8) & 0xFF,
            did & 0xFF,
            (raw_value >> 8) & 0xFF,
            raw_value & 0xFF,
            0x00,
            0x00,
        ])

    def _dynamic_telemetry(self) -> Dict[int, int]:
        """Generate realistic, gently varying 6.7L Power Stroke telemetry."""
        t = time.monotonic() - self._start_time
        wave = math.sin(t * 0.8)

        rpm = 1850.0 + 250.0 * wave
        rail_desired = 22100.0 + 1800.0 * wave
        rail_actual = rail_desired - 95.0 + 40.0 * math.cos(t)
        egt_f = 1120.0 + 110.0 * wave
        vgt_pct = 42.5 - 6.0 * wave
        boost_psi = 28.5 + 4.5 * wave
        trans_temp_f = 188.0 + 3.0 * math.sin(t * 0.2)

        return {
            0xF40C: int(rpm / 0.25),
            0x0340: int(rail_actual / 1.45038),
            0x0341: int(rail_desired / 1.45038),
            0x0352: int((egt_f + 40.0) / 0.18),
            0x0360: int(vgt_pct / 0.01),
            0x0318: int((boost_psi + 14.7) / 0.01),
            0x1E1C: int((trans_temp_f + 40.0) / 1.0),
        }

    def _handle_message(self, msg: can.Message) -> None:
        if len(msg.data) < 4 or msg.data[1] != 0x22:
            return

        did = (msg.data[2] << 8) | msg.data[3]
        tx_id = msg.arbitration_id
        rx_id: Optional[int] = None

        if tx_id == 0x7E0:
            rx_id = 0x7E8
        elif tx_id == 0x7E1:
            rx_id = 0x7E9
        else:
            return

        payload: Optional[bytes] = None
        if tx_id == 0x7E0 and did == 0xF190:
            payload = self._encode_ascii_did(did, self.VIN)
        elif tx_id == 0x7E0 and did == 0xF188:
            payload = self._encode_ascii_did(did, self.STRATEGY)
        else:
            values = self._dynamic_telemetry()
            if did in values:
                payload = self._encode_u16_did(did, values[did])

        if payload and self._bus is not None:
            resp = can.Message(
                arbitration_id=rx_id,
                data=payload,
                is_extended_id=False,
                is_fd=self.fd and len(payload) > 8,
            )
            self._bus.send(resp)

    def _run_loop(self) -> None:
        while not self._stop_event.is_set() and self._bus is not None:
            msg = self._bus.recv(timeout=0.05)
            if msg is not None:
                self._handle_message(msg)

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._bus = can.interface.Bus(
            interface=self.interface,
            channel=self.channel,
            fd=self.fd,
            receive_own_messages=False,
        )
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
            self._thread = None
        if self._bus is not None:
            self._bus.shutdown()
            self._bus = None

    def __enter__(self) -> "MockFordMD1Simulator":
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.stop()


if __name__ == "__main__":
    print(f"Starting MockFordMD1Simulator (VIN={MockFordMD1Simulator.VIN})...")
    with MockFordMD1Simulator() as sim:
        try:
            while True:
                time.sleep(1.0)
        except KeyboardInterrupt:
            print("\nStopping simulator.")
