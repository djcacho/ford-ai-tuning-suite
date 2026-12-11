import struct
import threading
import time
from typing import Optional, Tuple

import can
import serial


class STM32SerialBus(can.BusABC):
    """Driver serie USB CDC para el conector OBD2 basado en STM32G474.

    Protocolo binario de tramas fijas de 72 bytes (VCI_UsbCanFrame_t):
      - sof (1B): 0xAA
      - flags (1B): bit0=extended_id, bit1=is_fd, bit2=bitrate_switch, bit3=rtr, bit4=err
      - can_id (4B, uint32 LE)
      - dlc (1B): longitud útil (0..64)
      - data (64B): payload rellenado con ceros
      - eof (1B): 0x55
    """

    SOF = 0xAA
    EOF = 0x55

    CMD_PREFIX = 0xBB
    CMD_SELECT_BUS = 0x01
    CMD_SET_FD_MODE = 0x02

    BUS_HSCAN_6_14 = 0x01
    BUS_MSCAN_3_11 = 0x02
    BUS_AUX_12_13 = 0x03

    FRAME_STRUCT = struct.Struct("<BBIB64sB")
    FRAME_SIZE = FRAME_STRUCT.size  # 72 bytes

    FLAG_EXTENDED_ID = 0x01
    FLAG_IS_FD = 0x02
    FLAG_BRS = 0x04
    FLAG_RTR = 0x08
    FLAG_ERROR = 0x10

    def __init__(
        self,
        channel: str = "COM4",
        baudrate: int = 921600,
        fd: bool = True,
        obd_bus: int = BUS_HSCAN_6_14,
        timeout: float = 0.05,
        **kwargs,
    ) -> None:
        super().__init__(channel=channel, **kwargs)
        self.channel_info = f"STM32G474 USB CDC ({channel})"
        self.fd = fd
        self.obd_bus = obd_bus
        self._lock = threading.Lock()
        self._rx_buffer = bytearray()

        self._serial = serial.Serial(
            port=channel,
            baudrate=baudrate,
            timeout=timeout,
            write_timeout=1.0,
        )
        self.select_obd_bus(obd_bus)
        self.set_fd_mode(fd)

    def select_obd_bus(self, channel: int) -> None:
        """Conmuta el multiplexor TMUX1574 al bus OBD2 indicado."""
        if channel not in (
            self.BUS_HSCAN_6_14,
            self.BUS_MSCAN_3_11,
            self.BUS_AUX_12_13,
        ):
            raise ValueError(f"Canal de bus OBD inválido: {channel:#x}")
        cmd = bytes([self.CMD_PREFIX, self.CMD_SELECT_BUS, channel])
        with self._lock:
            self._serial.write(cmd)
            self._serial.flush()
        self.obd_bus = channel

    def set_fd_mode(self, enable_fd: bool) -> None:
        """Habilita o deshabilita el modo CAN-FD en el adaptador STM32G474."""
        cmd = bytes([self.CMD_PREFIX, self.CMD_SET_FD_MODE, 1 if enable_fd else 0])
        with self._lock:
            self._serial.write(cmd)
            self._serial.flush()
        self.fd = bool(enable_fd)

    def send(self, msg: can.Message, timeout: Optional[float] = None) -> None:
        """Empaqueta y envía un mensaje CAN/CAN-FD en trama VCI_UsbCanFrame_t de 72 bytes."""
        flags = 0
        if msg.is_extended_id:
            flags |= self.FLAG_EXTENDED_ID
        if msg.is_fd:
            flags |= self.FLAG_IS_FD
        if msg.bitrate_switch:
            flags |= self.FLAG_BRS
        if msg.is_remote_frame:
            flags |= self.FLAG_RTR
        if msg.is_error_frame:
            flags |= self.FLAG_ERROR

        payload = bytes(msg.data[:64])
        dlc = len(payload)
        padded_data = payload.ljust(64, b"\x00")

        frame = self.FRAME_STRUCT.pack(
            self.SOF,
            flags,
            msg.arbitration_id,
            dlc,
            padded_data,
            self.EOF,
        )
        with self._lock:
            self._serial.write(frame)
            self._serial.flush()

    def _recv_internal(
        self, timeout: Optional[float] = None
    ) -> Tuple[Optional[can.Message], bool]:
        """Lee y desempaqueta una trama VCI_UsbCanFrame_t de 72 bytes desde el puerto serie."""
        deadline = None if timeout is None else time.monotonic() + timeout

        while True:
            msg = self._try_extract_frame()
            if msg is not None:
                return msg, False

            if deadline is not None and time.monotonic() >= deadline:
                return None, False

            waiting = self._serial.in_waiting
            chunk = self._serial.read(waiting if waiting > 0 else 1)
            if chunk:
                self._rx_buffer.extend(chunk)
            elif timeout == 0:
                return None, False

    def _try_extract_frame(self) -> Optional[can.Message]:
        while len(self._rx_buffer) >= self.FRAME_SIZE:
            sof_idx = self._rx_buffer.find(bytes([self.SOF]))
            if sof_idx == -1:
                self._rx_buffer.clear()
                return None
            if sof_idx > 0:
                del self._rx_buffer[:sof_idx]
            if len(self._rx_buffer) < self.FRAME_SIZE:
                return None

            raw_frame = bytes(self._rx_buffer[: self.FRAME_SIZE])
            sof, flags, can_id, dlc, data, eof = self.FRAME_STRUCT.unpack(raw_frame)
            if sof == self.SOF and eof == self.EOF:
                del self._rx_buffer[: self.FRAME_SIZE]
                dlc_clamped = min(dlc, 64)
                return can.Message(
                    timestamp=time.time(),
                    arbitration_id=can_id,
                    is_extended_id=bool(flags & self.FLAG_EXTENDED_ID),
                    is_fd=bool(flags & self.FLAG_IS_FD),
                    bitrate_switch=bool(flags & self.FLAG_BRS),
                    is_remote_frame=bool(flags & self.FLAG_RTR),
                    is_error_frame=bool(flags & self.FLAG_ERROR),
                    dlc=dlc_clamped,
                    data=data[:dlc_clamped],
                )
            del self._rx_buffer[0]
        return None

    def shutdown(self) -> None:
        """Cierra el puerto serie USB CDC."""
        try:
            if hasattr(self, "_serial") and self._serial and self._serial.is_open:
                self._serial.close()
        finally:
            super().shutdown()
