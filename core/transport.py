import can
import isotp
from typing import Dict, Any, Optional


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

        bus_kwargs: Dict[str, Any] = {
            "interface": self.interface,
            "channel": self.channel,
            "bitrate": self.network_cfg.get("arbitration_bitrate", 500000),
            "fd": is_fd,
        }

        if is_fd:
            bus_kwargs["data_bitrate"] = self.network_cfg.get("data_bitrate", 2000000)

        self.bus = can.interface.Bus(**bus_kwargs)

    def get_isotp_stack(self, module_name: str = "ECM") -> isotp.CanStack:
        """Retorna una instancia ISO-TP configurada para el módulo solicitado (ECM, TCM, etc.)."""
        if self.bus is None:
            self.connect()

        if module_name in self._stacks:
            return self._stacks[module_name]

        modules = self.network_cfg.get("modules", {})
        if module_name not in modules:
            raise KeyError(f"Módulo '{module_name}' no definido en el perfil de red.")

        mod_cfg = modules[module_name]
        tx_id = int(mod_cfg["tx_id"], 16)
        rx_id = int(mod_cfg["rx_id"], 16)

        is_fd = self.network_cfg.get("protocol", "CAN_FD").upper() == "CAN_FD"

        address = isotp.Address(
            isotp.AddressingMode.Normal_11bits,
            txid=tx_id,
            rxid=rx_id,
        )

        params = {
            "stmin": 0,
            "blocksize": 8,
            "wftmax": 0,
            "ll_data_length": 64 if is_fd else 8,
            "tx_padding": 0xCC,
            "rx_flowcontrol_timeout": 1000,
            "rx_consecutive_frame_timeout": 1000,
            "can_fd": is_fd,
        }

        stack = isotp.CanStack(bus=self.bus, address=address, params=params)
        self._stacks[module_name] = stack
        return stack

    def close(self) -> None:
        """Cierra las pilas ISO-TP y libera el bus CAN."""
        self._stacks.clear()
        if self.bus is not None:
            self.bus.shutdown()
            self.bus = None
