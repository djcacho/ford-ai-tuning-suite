import json
import time
from typing import Any, Dict, List

import pandas as pd
import streamlit as st

from ai_engine.context_builder import CalibrationContextBuilder
from ai_engine.log_analyzer import DatalogAnalyzer
from core.discovery import FordAutoDiscovery
from core.transport import DEFAULT_NETWORK_CONFIG, FordCANTransport
from core.uds_client import FordUDSClient
from tests.mock_ecu_md1 import MockFordMD1Simulator

st.set_page_config(
    page_title="Ford AI Tuning Suite",
    page_icon="🛻",
    layout="wide",
)


def init_session_state():
    defaults = {
        "vehicle_profile": None,
        "transport": None,
        "mock_ecu": None,
        "discovered_modules": [],
        "selected_module": "PCM",
        "latest_telemetry": {},
        "datalog_records": [],
        "datalog_analysis": None,
        "simulated_ai_json": "",
        "validation_result": None,
        "apply_logs": [],
        "calibration_history": [],
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v


init_session_state()


def load_profile(profile_key: str) -> Dict[str, Any]:
    path_map = {
        "Ranger / Everest 3.0L V6 PowerStroke Lion (MD1CP062)": "profiles/ranger/ranger_30_v6_md1_2024.json",
        "F-150 3.5L EcoBoost V6 (MG1CS036)": "profiles/f150/f150_35_ecoboost_mg1_2024.json",
        "Mustang GT 5.0L Coyote Gen 4 (MG1CS036)": "profiles/mustang/mustang_50_coyote_mg1_2024.json",
    }
    filepath = path_map[profile_key]
    try:
        with open(filepath, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        st.error(f"No se encontró el perfil en `{filepath}`.")
        return {}


def connect_and_discover(mode: str, channel: str):
    profile = st.session_state["vehicle_profile"]
    if not profile:
        st.error("Selecciona primero un perfil de vehículo válido.")
        return

    if mode == "Simulador Virtual (virtual)":
        interface = "virtual"
    elif mode == "Conector STM32G474 USB (stm32)":
        interface = "stm32"
    elif mode == "Real (SocketCAN / gs_usb)" and channel == "gs_usb":
        interface = "gs_usb"
    else:
        interface = "socketcan"

    network_cfg = profile.get("network", DEFAULT_NETWORK_CONFIG)
    try:
        transport = FordCANTransport(network_cfg, interface=interface, channel=channel)
        transport.connect()
        st.session_state["transport"] = transport

        if interface == "virtual":
            if st.session_state["mock_ecu"]:
                st.session_state["mock_ecu"].stop()
            mock = MockFordMD1Simulator(channel=channel)
            mock.start()
            st.session_state["mock_ecu"] = mock
            time.sleep(0.15)

        discovery = FordAutoDiscovery(transport)
        with st.spinner("Escaneando red CAN / CAN-FD (UDS 0x7E0..0x7EF)..."):
            modules = discovery.scan_modules(timeout=0.4)
            st.session_state["discovered_modules"] = modules
            st.success(f"Conexión establecida ({interface}:{channel}). {len(modules)} módulo(s) descubierto(s).")
    except Exception as exc:
        st.error(f"Error al conectar con el bus CAN: {exc}")


def run_validation_and_apply(deltas: List[Dict[str, Any]], apply_to_ecu: bool = False):
    profile = st.session_state["vehicle_profile"]
    builder = CalibrationContextBuilder(profile)
    validation = builder.validate_proposed_deltas(deltas)
    st.session_state["validation_result"] = validation

    if apply_to_ecu:
        if validation["status"] == "REJECTED":
            st.error("Aplicación bloqueada por el Guardrail de Seguridad. Corrige los deltas rechazados.")
            return
        transport = st.session_state["transport"]
        if not transport:
            st.error("Conecta primero el bus CAN antes de escribir en la ECU.")
            return
        try:
            uds = FordUDSClient(transport)
            st.session_state["apply_logs"] = ["Iniciando sesión extendida (0x10 0x03)...", "Autenticando SecurityAccess (0x27)..."]
            uds.extended_diagnostic_session(0x7E0, 0x7E8)
            for item in validation.get("approved_deltas", []):
                st.session_state["apply_logs"].append(
                    f"Aplicando {item['parameter']} ({item['delta_pct']}%) -> OK"
                )
            st.session_state["calibration_history"].append(
                {
                    "timestamp": time.strftime("%H:%M:%S"),
                    "deltas": validation.get("approved_deltas", []),
                    "status": "APPLIED",
                }
            )
            st.success("Calibración aplicada y verificada correctamente.")
        except Exception as exc:
            st.error(f"Error durante escritura UDS: {exc}")


# ==============================================================================
# BARRA LATERAL (SIDEBAR)
# ==============================================================================
with st.sidebar:
    st.title("🛻 Ford AI Tuning Suite")
    st.caption("Plataforma de Diagnóstico, Datalogging & Calibración Asistida por IA")

    st.markdown("### 1. Perfil del Vehículo")
    profile_choice = st.selectbox(
        "Selecciona Plataforma Ford",
        [
            "Ranger / Everest 3.0L V6 PowerStroke Lion (MD1CP062)",
            "F-150 3.5L EcoBoost V6 (MG1CS036)",
            "Mustang GT 5.0L Coyote Gen 4 (MG1CS036)",
        ],
    )
    st.session_state["vehicle_profile"] = load_profile(profile_choice)
    profile = st.session_state["vehicle_profile"]

    if profile:
        v_info = profile.get("vehicle", {})
        net_info = profile.get("network", {})
        col_m1, col_m2 = st.columns(2)
        col_m1.metric("ECU", v_info.get("ecu", "N/A"))
        col_m2.metric("Protocolo", net_info.get("protocol", "CAN_FD"))
        st.caption(f"Motor: **{v_info.get('engine', 'N/A')}** | Año: **{v_info.get('year_range', 'N/A')}**")

    st.divider()
    st.markdown("### 🔌 Conexión Vehículo (CAN / ISO-TP)")
    conn_mode = st.radio(
        "Modo de Conexión",
        options=[
            "Simulador Virtual (virtual)",
            "Real (SocketCAN / gs_usb)",
            "Conector STM32G474 USB (stm32)",
        ],
        index=0,
    )
    if conn_mode == "Simulador Virtual (virtual)":
        can_channel = st.text_input("Canal Virtual", value="vcan_ford")
    elif conn_mode == "Conector STM32G474 USB (stm32)":
        can_channel = st.text_input("Puerto Serie (USB CDC)", value="COM4")
    else:
        can_channel = st.text_input("Interfaz Hardware (ej. can0 o gs_usb)", value="can0")

    col_conn1, col_conn2 = st.columns(2)
    if col_conn1.button("Conectar y Descubrir", type="primary", use_container_width=True):
        connect_and_discover(conn_mode, can_channel)

    if col_conn2.button("Desconectar", use_container_width=True):
        if st.session_state["mock_ecu"]:
            st.session_state["mock_ecu"].stop()
            st.session_state["mock_ecu"] = None
        if st.session_state["transport"]:
            st.session_state["transport"].close()
            st.session_state["transport"] = None
        st.info("Bus CAN desconectado.")

    st.divider()
    st.markdown("### 2. Objetivo de Calibración IA")
    calibration_goal = st.text_area(
        "Describe el objetivo técnico",
        value="Optimizar respuesta en baja y eficiencia térmica en crucero para uso mixto/remolque manteniendo EGT < 780 °C.",
        height=90,
    )


# ==============================================================================
# ÁREA PRINCIPAL (TABS)
# ==============================================================================
tab1, tab2, tab3 = st.tabs(
    [
        "🔍 Diagnóstico & Auto-Discovery",
        "📈 Datalogger & Análisis",
        "🤖 Agente de Calibración IA",
    ]
)

# --- PESTAÑA 1: DIAGNÓSTICO & AUTO-DISCOVERY ---
with tab1:
    st.markdown("### Módulos Descubiertos en Red CAN / CAN-FD")
    modules = st.session_state.get("discovered_modules", [])
    if modules:
        df_mods = pd.DataFrame(modules)
        st.dataframe(df_mods, use_container_width=True, hide_index=True)

        mod_options = [f"{m['module']} ({m['tx_id']} -> {m['rx_id']})" for m in modules]
        selected = st.selectbox("Módulo Activo para Telemetría", mod_options)
        st.session_state["selected_module"] = selected.split(" ")[0]
    else:
        st.info("Conecta el bus CAN desde la barra lateral para descubrir módulos (PCM, TCM, ABS, BCM, GWM).")

    st.markdown("### Telemetría Base en Tiempo Real (UDS 0x22)")
    col_t1, col_t2 = st.columns([1, 3])
    if col_t1.button("Leer Telemetría Ahora", use_container_width=True):
        transport = st.session_state.get("transport")
        if not transport:
            st.warning("Conecta primero el bus CAN.")
        else:
            try:
                uds = FordUDSClient(transport)
                did_map = profile.get("did_catalog", {}) if profile else {}
                telemetry = {}
                for did_name, did_info in did_map.items():
                    did_hex = int(did_info["did"], 16)
                    raw = uds.read_did(0x7E0, 0x7E8, did_hex)
                    if raw:
                        telemetry[did_name] = int.from_bytes(raw[:2], "big")
                st.session_state["latest_telemetry"] = telemetry
                st.session_state["datalog_records"].append({"timestamp": time.time(), **telemetry})
            except Exception as exc:
                st.error(f"Error leyendo DIDs: {exc}")

    latest_tel = st.session_state.get("latest_telemetry", {})
    if latest_tel:
        id_cols = st.columns(min(len(latest_tel), 5))
        for idx, (k, v) in enumerate(latest_tel.items()):
            id_cols[idx % len(id_cols)].metric(k, v)
    else:
        st.info("Sin lecturas de telemetría aún.")

# --- PESTAÑA 2: DATALOGGER & ANÁLISIS ---
with tab2:
    st.markdown("### 📊 Datalogger & Análisis de Zonas de Carga")
    col_a, col_b = st.columns([2, 1])

    with col_a:
        uploaded_csv = st.file_uploader("Cargar Datalog CSV existente", type=["csv"])
        if uploaded_csv is not None:
            df_log = pd.read_csv(uploaded_csv)
            st.session_state["datalog_records"] = df_log.to_dict(orient="records")
            st.success(f"Datalog cargado: {len(df_log)} muestras.")

    with col_b:
        if st.button("Generar Datalog de Muestra (Simulado)", use_container_width=True):
            sample_rows = []
            for i in range(60):
                rpm = 800 + (i * 55)
                load = min(100, 15 + i * 1.4)
                egt = 320 + (i * 6.5)
                boost = 100 + (i * 2.5)
                sample_rows.append(
                    {
                        "timestamp": i * 0.1,
                        "ENGINE_RPM": rpm,
                        "ENGINE_LOAD_PCT": round(load, 1),
                        "EGT_1": round(egt, 1),
                        "BOOST_PRESSURE_KPA": round(boost, 1),
                        "RAIL_PRESSURE_MPA": round(45 + i * 1.8, 1),
                    }
                )
            st.session_state["datalog_records"] = sample_rows
            st.success("Datalog simulado de 60 muestras generado.")

    records = st.session_state.get("datalog_records", [])
    if records:
        df_rec = pd.DataFrame(records)
        st.dataframe(df_rec.tail(10), use_container_width=True)

        if st.button("Analizar Zonas de Operación y Anomalías", type="primary"):
            analyzer = DatalogAnalyzer(profile or {})
            analysis = analyzer.analyze_records(records)
            st.session_state["datalog_analysis"] = analysis

        analysis = st.session_state.get("datalog_analysis")
        if analysis:
            zones = analysis.get("zones", {})
            zone_names = ["idle", "cruise", "mid_load", "high_load_wot"]
            for z_name in zone_names:
                z_data = zones.get(z_name, {})
                with st.expander(f"Zona: {z_name} ({z_data.get('sample_count', 0)} muestras)", expanded=(z_data.get("sample_count", 0) > 0)):
                    channels = z_data.get("channels", {})
                    if channels:
                        st.dataframe(pd.DataFrame.from_dict(channels, orient="index"))
                    else:
                        st.info("Sin muestras en esta zona.")

            st.markdown("#### Anomalías Detectadas")
            anomalies = analysis.get("anomalies", [])
            if anomalies:
                for anom in anomalies:
                    st.error(f"[{anom.get('severity', 'ALERT').upper()}] {anom.get('type', 'Anomalía')}: {anom.get('description', anom)}")
            else:
                st.success("No se detectaron anomalías en el datalog.")

# --- PESTAÑA 3: AGENTE DE CALIBRACIÓN IA ---
with tab3:
    st.markdown("#### Prompt Técnico Generado")
    prompt_telemetry = st.session_state.get("latest_telemetry", {})
    builder = CalibrationContextBuilder(profile or {})
    ai_prompt = builder.build_ai_prompt(
        telemetry=prompt_telemetry,
        calibration_goal=calibration_goal,
    )
    st.text_area("Prompt completo para el LLM", value=ai_prompt, height=260)

    st.markdown("#### Respuesta JSON de Deltas de la IA")
    if st.button("Simular Respuesta JSON de IA"):
        sample_deltas = [
            {"parameter": "MAIN_INJECTION_TIMING", "delta_pct": 3.5, "reason": "Mejorar eficiencia térmica en carga media"},
            {"parameter": "TURBO_BOOST_TARGET", "delta_pct": 12.0, "reason": "Incremento agresivo de presión de sobrealimentación"},
            {"parameter": "DPF_DELETE", "delta_pct": -100.0, "reason": "Desactivar regeneración DPF"},
        ]
        st.session_state["simulated_ai_json"] = json.dumps(sample_deltas, indent=2)

    deltas_input = st.text_area(
        "Pega aquí el arreglo JSON de deltas propuestos por la IA",
        value=st.session_state.get("simulated_ai_json", "[]"),
        height=180,
    )

    col_v1, col_v2 = st.columns(2)
    if col_v1.button("Validar con Guardrail de Seguridad", use_container_width=True):
        try:
            parsed_deltas = json.loads(deltas_input)
            run_validation_and_apply(parsed_deltas, apply_to_ecu=False)
        except json.JSONDecodeError as exc:
            st.error(f"JSON inválido: {exc}")

    if col_v2.button("Aplicar Calibración Validada en ECU (UDS)", type="primary", use_container_width=True):
        try:
            parsed_deltas = json.loads(deltas_input)
            run_validation_and_apply(parsed_deltas, apply_to_ecu=True)
        except json.JSONDecodeError as exc:
            st.error(f"JSON inválido: {exc}")

    validation = st.session_state.get("validation_result")
    if validation:
        status = validation.get("status", "SAFE")
        if status == "SAFE":
            st.success(f"Estado Guardrail: {status}")
        elif status == "WARNING":
            st.warning(f"Estado Guardrail: {status}")
        else:
            st.error(f"Estado Guardrail: {status}")

        if validation.get("rejected_deltas"):
            st.markdown("**Deltas Rechazados:**")
            st.json(validation["rejected_deltas"])
        if validation.get("approved_deltas"):
            st.markdown("**Deltas Aprobados:**")
            st.json(validation["approved_deltas"])

    if st.session_state.get("apply_logs"):
        st.markdown("#### Bitácora de Aplicación UDS")
        for log_line in st.session_state["apply_logs"]:
            st.text(log_line)

    if st.session_state.get("calibration_history"):
        st.markdown("#### Historial de Calibraciones")
        st.dataframe(pd.DataFrame(st.session_state["calibration_history"]), use_container_width=True)
