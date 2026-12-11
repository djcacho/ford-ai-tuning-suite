import json
from typing import Dict, Any, List


class CalibrationContextBuilder:
    """Construye el contexto técnico para el agente IA y aplica guardrails determinísticos."""

    TELEMETRY_LIMIT_MAP = {
        "egt_turbine_inlet": ("max_sustained_egt_f", "°F"),
        "rail_pressure_actual": ("max_rail_pressure_psi", "psi"),
        "trans_fluid_temp": ("max_trans_temp_f", "°F"),
        "torque_request_actual": ("max_torque_request_nm", "Nm"),
    }

    def __init__(self, profile: Dict[str, Any]):
        self.profile = profile
        self.metadata = profile.get("metadata", {})
        self.identity = profile.get("detected_identity", {})
        self.guardrails = profile.get("ai_safety_guardrails", {})

    def validate_telemetry(self, telemetry: Dict[str, float]) -> Dict[str, Any]:
        """Evalúa la telemetría actual contra los límites físicos del perfil."""
        violations: List[Dict[str, Any]] = []

        for pid_name, (limit_key, unit) in self.TELEMETRY_LIMIT_MAP.items():
            if pid_name not in telemetry or limit_key not in self.guardrails:
                continue

            current_val = telemetry[pid_name]
            max_allowed = self.guardrails[limit_key]

            if current_val > max_allowed:
                violations.append({
                    "parameter": pid_name,
                    "measured": current_val,
                    "limit": max_allowed,
                    "unit": unit,
                    "excess": round(current_val - max_allowed, 2),
                })

        return {
            "status": "VIOLATION" if violations else "SAFE",
            "violations": violations,
            "checked_parameters": len(telemetry),
        }

    def build_ai_prompt(self, telemetry: Dict[str, float], calibration_goal: str) -> str:
        """Genera el prompt estructurado con identidad del vehículo, guardrails y telemetría."""
        validation = self.validate_telemetry(telemetry)
        allowed_tables = self.guardrails.get("calibration_tables", [])

        prompt = f"""
### CONTEXTO DE VEHÍCULO Y ECU
- Plataforma: {self.metadata.get('platform', 'Desconocida')}
- Motor: {self.metadata.get('engine', 'Desconocido')}
- Familia ECU / TCM: {self.metadata.get('ecu_family', 'N/A')} / {self.metadata.get('tcm_family', 'N/A')}
- VIN: {self.identity.get('vin', 'N/A')}
- Estrategia Calibración: {self.identity.get('ecu_strategy', 'N/A')}

### OBJETIVO DE CALIBRACIÓN
{calibration_goal}

### LÍMITES FÍSICOS INVIOLABLES (GUARDRAILS)
{json.dumps(self.guardrails, indent=2)}

### TABLAS PERMITIDAS PARA AJUSTE
{json.dumps(allowed_tables, indent=2)}

### TELEMETRÍA EN VIVO Y ESTADO DE SEGURIDAD
Estado: {validation['status']}
Datos: {json.dumps(telemetry, indent=2)}
Alertas activas: {json.dumps(validation['violations'], indent=2)}

### INSTRUCCIONES
1. Analiza las desviaciones en la telemetría respecto al objetivo.
2. Propón únicamente deltas sobre las tablas listadas en TABLAS PERMITIDAS.
3. Si existe una alerta activa en Alertas activas, prioriza la reducción térmica o de presión antes de solicitar más potencia.
4. Responde en formato JSON con una lista de objetos: {{"table": str, "cell_region": str, "delta_pct": float, "rationale": str}}.
""".strip()

        return prompt

    def filter_ai_deltas(self, proposed_deltas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filtra y bloquea cualquier delta sugerido por la IA sobre tablas no autorizadas o fuera de rango."""
        allowed_tables = set(self.guardrails.get("calibration_tables", []))
        approved: List[Dict[str, Any]] = []

        for item in proposed_deltas:
            table = item.get("table", "")
            delta_pct = float(item.get("delta_pct", 0.0))

            if table not in allowed_tables:
                item["blocked"] = True
                item["block_reason"] = f"Tabla '{table}' no permitida por el perfil."
                approved.append(item)
                continue

            if abs(delta_pct) > 8.0:
                item["original_delta_pct"] = delta_pct
                item["delta_pct"] = 8.0 if delta_pct > 0 else -8.0
                item["clamped"] = True

            item["blocked"] = False
            approved.append(item)

        return approved
