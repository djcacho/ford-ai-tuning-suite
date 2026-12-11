import can
import isotp
from typing import Dict, Any, Optional

from core.stm32_bus import STM32SerialBus

DEFAULT_NETWORK_CONFIG: Dict[str, Any] = {
    "protocol": "CAN_FD",
    "nominal_bitrate": 500000,
    "arbitration_bitrate": 500000,
    "data_bitrate": 2000000,
    "obd_pins": [6, 14],
    "modules": {
        "ECM": {"tx_id": "0x7E0", "rx_id": "0x7E8"},
        "TCM": {"tx_id": "0x7E1", "rx_id": "0x7E9"},
    },
}


class FordCANTransport:
    """Capa de transporte CAN / CAN-FD + ISO-TP (ISO 15765-2) para módulos Ford."""

    def __init__(self, network_cfg: Dict[str, Any], interface: str = "socketcan", channel: str = "can0"):
        self.network_cfg = network_cfg
        self.interface = interface
        self.channel = channel
        self.bus: Optional[can.BusABC] = None
        self._stacks: Dict[str, isotp.CanStack] = {}

    def connect(self) -> None:
        """Inicializa el bus físico CAN o CAN-FD según el perfil del vehículo."""
        protocol = self.network_cfg.get("protocol", "CAN_FD").upper()
        is_fd = protocol == "CAN_FD"

        if self.interface == "virtual":
            self.bus = can.interface.Bus(interface="virtual", channel=self.channel, fd=is_fd)
        elif self.interface == "socketcan":
            self.bus = can.interface.Bus(
                interface="socketcan",
                channel=self.channel,
                fd=is_fd,
                bitrate=self.network_cfg.get("nominal_bitrate", 500000),
                data_bitrate=self.network_cfg.get("data_bitrate", 2000000) if is_fd else None,
            )
        elif self.interface == "gs_usb":
            self.bus = can.interface.Bus(
                interface="gs_usb",
                channel=0,
                bitrate=self.network_cfg.get("nominal_bitrate", 500000),
            )
        elif self.interface == "stm32":
            obd_pins = self.network_cfg.get("obd_pins", "6_14")
            if isinstance(obd_pins, (list, tuple)):
                pins_key = "_".join(str(p) for p in obd_pins)
            else:
                pins_key = (
                    str(obd_pins).strip().upper().replace("-", "_").replace("/", "_")
                )

            pin_to_mux = {
                "6_14": STM32SerialBus.BUS_HSCAN_6_14,
                "HSCAN": STM32SerialBus.BUS_HSCAN_6_14,
                "HS_CAN": STM32SerialBus.BUS_HSCAN_6_14,
                "3_11": STM32SerialBus.BUS_MSCAN_3_11,
                "MSCAN": STM32SerialBus.BUS_MSCAN_3_11,
                "MS_CAN": STM32SerialBus.BUS_MSCAN_3_11,
                "12_13": STM32SerialBus.BUS_AUX_12_13,
                "AUX": STM32SerialBus.BUS_AUX_12_13,
            }
            mux_channel = pin_to_mux.get(pins_key, STM32SerialBus.BUS_HSCAN_6_14)
            self.bus = STM32SerialBus(
                channel=self.channel,
                fd=is_fd,
                obd_bus=mux_channel,
            )
        else:
            raise ValueError(f"Interfaz CAN no soportada: {self.interface}")

    def get_isotp_stack(self, module_name: str, tx_id: int, rx_id: int) -> isotp.CanStack:
        """Crea o retorna un stack ISO-TP (ISO 15765-2) para un módulo específico (ej. PCM, TCM)."""
        if not self.bus:
            raise RuntimeError("El bus CAN no está conectado. Llama a connect() primero.")

        if module_name in self._stacks:
            return self._stacks[module_name]

        is_fd = self.network_cfg.get("protocol", "CAN_FD").upper() == "CAN_FD"
        addr_mode = isotp.AddressingMode.Normal_11bits if tx_id <= 0x7FF else isotp.AddressingMode.Normal_29bits

        address = isotp.Address(addr_mode, txid=tx_id, rxid=rx_id)
        params = {
            "stmin": 0,
            "blocksize": 8,
            "wftmax": 0,
            "tx_data_length": 64 if is_fd else 8,
            "tx_padding": 0xCC,
            "rx_flowcontrol_timeout": 1000,
            "rx_consecutive_frame_timeout": 1000,
            "can_fd": is_fd,
            "bitrate_switch": is_fd,
        }

        stack = isotp.CanStack(bus=self.bus, address=address, params=params)
        self._stacks[module_name] = stack
        return stack

    def close(self) -> None:
        if self.bus:
            self.bus.shutdown()
            self.bus = None
        self._stacks.clear()
