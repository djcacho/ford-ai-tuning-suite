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
    page_icon="🚚",
    layout="wide",
)


def init_session_state() -> None:
    defaults = {
        "connected": False,
        "simulator": None,
        "transport": None,
        "uds_ecm": None,
        "uds_tcm": None,
        "discovery_result": None,
        "telemetry_history": [],
        "latest_telemetry": {},
        "simulated_ai_json": "",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def disconnect_vehicle() -> None:
    for key in ("uds_ecm", "uds_tcm"):
        client = st.session_state.get(key)
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        st.session_state[key] = None

    transport = st.session_state.get("transport")
    if transport is not None:
        try:
            transport.disconnect()
        except Exception:
            pass
        st.session_state["transport"] = None

    sim = st.session_state.get("simulator")
    if sim is not None:
        try:
            sim.stop()
        except Exception:
            pass
        st.session_state["simulator"] = None

    st.session_state["connected"] = False
    st.session_state["discovery_result"] = None


def connect_and_discover(mode: str, channel: str) -> None:
    disconnect_vehicle()
    is_virtual = mode.startswith("Simulador Virtual")
    interface = "virtual" if is_virtual else "socketcan"

    if is_virtual:
        sim = MockFordMD1Simulator(channel=channel, interface="virtual", fd=True)
        sim.start()
        time.sleep(0.15)
        st.session_state["simulator"] = sim

    transport = FordCANTransport(
        network_cfg=DEFAULT_NETWORK_CONFIG,
        interface=interface,
        channel=channel,
    )
    st.session_state["transport"] = transport

    uds_ecm = FordUDSClient(
        tx_id=0x7E0,
        rx_id=0x7E8,
        interface=interface,
        channel=channel,
        fd=True,
        timeout=1.5,
    )
    discovery = FordAutoDiscovery(uds_ecm, profiles_dir="profiles")
    result = discovery.discover()

    profile = result.get("profile")
    uds_tcm = None
    if profile:
        modules = profile.get("network", {}).get("modules", {})
        tcm_cfg = modules.get("TCM", {})
        tcm_tx = int(tcm_cfg.get("tx_id", "0x7E1"), 16)
        tcm_rx = int(tcm_cfg.get("rx_id", "0x7E9"), 16)
        uds_tcm = FordUDSClient(
            tx_id=tcm_tx,
            rx_id=tcm_rx,
            interface=interface,
            channel=channel,
            fd=True,
            timeout=1.5,
        )

    st.session_state["uds_ecm"] = uds_ecm
    st.session_state["uds_tcm"] = uds_tcm
    st.session_state["discovery_result"] = result
    st.session_state["connected"] = True
    st.session_state["telemetry_history"] = []
    st.session_state["latest_telemetry"] = {}


def poll_live_pids(profile: Dict[str, Any]) -> Dict[str, float]:
    telemetry: Dict[str, float] = {}
    pids_cfg = profile.get("pids", {})

    uds_ecm = st.session_state.get("uds_ecm")
    if uds_ecm is not None:
        for pid_name, cfg in pids_cfg.get("ECM", {}).items():
            try:
                telemetry[pid_name] = round(float(uds_ecm.read_pid(cfg)), 2)
            except Exception:
                pass

    uds_tcm = st.session_state.get("uds_tcm")
    if uds_tcm is not None:
        for pid_name, cfg in pids_cfg.get("TCM", {}).items():
            try:
                telemetry[pid_name] = round(float(uds_tcm.read_pid(cfg)), 2)
            except Exception:
                pass

    if telemetry:
        st.session_state["latest_telemetry"] = telemetry
        st.session_state["telemetry_history"].append(telemetry)
        if len(st.session_state["telemetry_history"]) > 100:
            st.session_state["telemetry_history"] = st.session_state["telemetry_history"][-100:]
    return telemetry


init_session_state()

st.title("Ford AI Tuning Suite")
st.caption("Plataforma de telemetría CAN-FD / UDS, análisis de datalogs y calibración asistida por IA con guardrails físicos.")

# --- BARRA LATERAL ---
with st.sidebar:
    st.header("Configuración de Conexión")
    connection_mode = st.radio(
        "Modo de conexión",
        [
            "Simulador Virtual (F-250 6.7L MD1)",
            "Interfaz CAN-FD Real (socketcan)",
        ],
    )
    can_channel = st.text_input("Canal CAN", value="can0")

    col_btn1, col_btn2 = st.columns(2)
    with col_btn1:
        if st.button("Conectar y Autodescubrir", type="primary", use_container_width=True):
            try:
                connect_and_discover(connection_mode, can_channel)
                st.success("Vehículo detectado.")
            except Exception as exc:
                st.error(f"Error de conexión: {exc}")
    with col_btn2:
        if st.button("Desconectar", use_container_width=True):
            disconnect_vehicle()
            st.info("Desconectado.")

    st.divider()
    st.header("Objetivo de Calibración")
    calibration_goal = st.selectbox(
        "calibration_goal",
        [
            "Optimización de par en remolque (Tow Safe) manteniendo EGT bajo control",
            "Eficiencia de combustible en crucero y respuesta suave de acelerador",
            "Máximo rendimiento seguro respetando límites de turbo y riel",
            "Diagnóstico y suavizado de cambios de transmisión (10R140)",
        ],
    )

# --- PANEL SUPERIOR: IDENTIDAD Y PERFIL ---
discovery_result = st.session_state.get("discovery_result")
if not discovery_result or not discovery_result.get("profile"):
    st.info("Conecta el vehículo o inicia el Simulador Virtual en la barra lateral para comenzar.")
    st.stop()

profile = discovery_result["profile"]
meta = profile.get("metadata", {})
vin = discovery_result.get("vin", "N/A")
strategy = discovery_result.get("strategy", "N/A")
builder = CalibrationContextBuilder(profile)

st.subheader("Identidad Detectada del Vehículo")
id_cols = st.columns(5)
id_cols[0].metric("VIN", vin)
id_cols[1].metric("Año / Plataforma", f"{meta.get('model_year', '')} {meta.get('make', '')} {meta.get('model', '')}".strip())
id_cols[2].metric("Motor", meta.get("engine", "N/A"))
id_cols[3].metric("Estrategia ECU (0xF188)", strategy)
id_cols[4].metric("Familia ECU / TCM", f"{meta.get('ecu', 'N/A')} / {meta.get('tcu', 'N/A')}")

with st.expander("Perfil JSON Cargado"):
    st.json(profile)

# --- PESTAÑAS PRINCIPALES ---
tab1, tab2, tab3 = st.tabs([
    "Telemetría en Vivo y Guardrails",
    "Análisis de Datalogs CSV",
    "Agente de Calibración IA",
])

# --- PESTAÑA 1: TELEMETRÍA EN VIVO Y GUARDRAILS ---
with tab1:
    ctrl_col1, ctrl_col2 = st.columns([1, 3])
    with ctrl_col1:
        if st.button("Leer PIDs ECM y TCM", type="primary"):
            poll_live_pids(profile)
    with ctrl_col2:
        auto_poll = st.checkbox("Muestreo automático cada 1.5s", value=False)

    if not st.session_state["latest_telemetry"]:
        poll_live_pids(profile)

    telemetry = st.session_state["latest_telemetry"]
    validation = builder.validate_telemetry(telemetry)
    status = validation.get("status", "SAFE")

    if status == "SAFE":
        st.success(f"ESTADO DE SEGURIDAD: SAFE ({validation.get('checked_parameters', 0)} parámetros verificados dentro de límites físicos)")
    else:
        st.error(f"ESTADO DE SEGURIDAD: VIOLATION ({len(validation.get('violations', []))} violaciones detectadas)")
        for v in validation.get("violations", []):
            st.warning(
                f"{v['parameter']}: medido {v['measured']} {v.get('unit', '')} "
                f"(límite {v['limit']} {v.get('unit', '')}, exceso {v['excess']})"
            )

    ecm_pids = profile.get("pids", {}).get("ECM", {})
    tcm_pids = profile.get("pids", {}).get("TCM", {})

    st.markdown("#### PIDs del ECM")
    if ecm_pids:
        ecm_cols = st.columns(min(4, len(ecm_pids)))
        for idx, (pid_name, cfg) in enumerate(ecm_pids.items()):
            val = telemetry.get(pid_name, 0.0)
            ecm_cols[idx % len(ecm_cols)].metric(
                label=f"{pid_name} ({cfg.get('unit', '')})",
                value=val,
            )

    st.markdown("#### PIDs del TCM")
    if tcm_pids:
        tcm_cols = st.columns(min(4, len(tcm_pids)))
        for idx, (pid_name, cfg) in enumerate(tcm_pids.items()):
            val = telemetry.get(pid_name, 0.0)
            tcm_cols[idx % len(tcm_cols)].metric(
                label=f"{pid_name} ({cfg.get('unit', '')})",
                value=val,
            )

    st.markdown("#### Tendencia de Telemetría")
    history = st.session_state.get("telemetry_history", [])
    if history:
        df_hist = pd.DataFrame(history)
        selected_cols = st.multiselect(
            "Canales a graficar",
            options=list(df_hist.columns),
            default=list(df_hist.columns)[:4],
        )
        if selected_cols:
            st.line_chart(df_hist[selected_cols])

    if auto_poll:
        time.sleep(1.5)
        poll_live_pids(profile)
        st.rerun()

# --- PESTAÑA 2: ANÁLISIS DE DATALOGS CSV ---
with tab2:
    uploaded_csv = st.file_uploader("Sube un archivo CSV de datalog", type=["csv"])
    if uploaded_csv is not None:
        df_csv = pd.read_csv(uploaded_csv)
        st.write(f"Muestras cargadas: {len(df_csv)}")
        numeric_df = df_csv.select_dtypes(include=["number"])
        samples: List[Dict[str, float]] = numeric_df.to_dict(orient="records")

        analyzer = DatalogAnalyzer(profile)
        analysis = analyzer.analyze(samples)

        st.markdown("#### Estadísticas por Zona de RPM")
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
        value=st.session_state.get("simulated_ai_json", ""),
        height=180,
    )

    if st.button("Evaluar Deltas con Guardrails (filter_ai_deltas)", type="primary"):
        try:
            proposed = json.loads(deltas_input)
            if not isinstance(proposed, list):
                st.error("El JSON debe ser una lista de objetos de delta.")
            else:
                filtered = builder.filter_ai_deltas(proposed)
                approved = [d for d in filtered if not d.get("blocked") and not d.get("clamped")]
                clamped = [d for d in filtered if not d.get("blocked") and d.get("clamped")]
                blocked = [d for d in filtered if d.get("blocked")]

                res_cols = st.columns(3)
                res_cols[0].metric("Aprobados", len(approved))
                res_cols[1].metric("Recortados (Clamped)", len(clamped))
                res_cols[2].metric("Bloqueados (Blocked)", len(blocked))

                st.markdown("##### Detalle de Evaluación")
                for item in filtered:
                    if item.get("blocked"):
                        st.error(f"BLOCKED - {item.get('parameter')}: {item.get('block_reason', 'Bloqueado por seguridad')}")
                    elif item.get("clamped"):
                        st.warning(
                            f"CLAMPED - {item.get('parameter')}: original {item.get('original_delta_pct')}% "
                            f"-> recortado a {item.get('delta_pct')}%"
                        )
                    else:
                        st.success(f"APPROVED - {item.get('parameter')}: {item.get('delta_pct')}%")
        except Exception as exc:
            st.error(f"Error al procesar JSON: {exc}")
