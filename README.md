# Ford AI Tuning Suite

Suite modular en Python para diagnóstico, telemetría UDS sobre CAN-FD, análisis de datalogs y generación de prompts de calibración asistida por IA con guardrails de seguridad para vehículos Ford (Super Duty Power Stroke, F-150 EcoBoost y F-150 / Mustang Coyote).

## Arquitectura Completa

```text
ford-ai-tuning-suite/
├── core/
│   ├── transport.py          # FordCANTransport: capa CAN / CAN-FD sobre python-can (socketcan / virtual)
│   ├── uds_client.py         # FordUDSClient: lectura de VIN (0xF190), estrategia (0xF188) y PIDs vía UDS 0x22
│   └── discovery.py          # FordAutoDiscovery: emparejamiento automático de vehículo por WMI y código de motor
├── profiles/
│   ├── super_duty/
│   │   └── f250_67_powerstroke_md1_2025.json   # F-250 6.7L Power Stroke (Bosch MD1CS006, 10R140)
│   └── f150/
│       ├── f150_35_ecoboost_mg1_2024.json    # F-150 3.5L EcoBoost V6 (Bosch MG1CS036, 10R80)
│       └── f150_50_coyote_mg1_2024.json      # F-150 / Mustang 5.0L Coyote V8 (Bosch MG1CS036, 10R80)
├── ai_engine/
│   ├── context_builder.py    # CalibrationContextBuilder: construye prompts con telemetría y ai_safety_guardrails
│   └── log_analyzer.py       # DatalogAnalyzer: estadísticas por zona RPM/carga y detección de anomalías
├── tests/
│   └── mock_ecu_md1.py       # MockFordMD1Simulator: simulador ECU/TCM sobre bus virtual python-can
├── main.py                   # Orquestador CLI con soporte en vivo, CSV y modo --simulate
└── requirements.txt          # Dependencias (python-can, can-isotp, pydantic)
```

## Módulos Principales

- **`core/`**:
  - `FordCANTransport` (`core/transport.py`): gestiona la conexión al bus CAN / CAN-FD (`500 kbps` nominal / `2 Mbps` datos) tanto en hardware real (`socketcan`) como en bus `virtual`.
  - `FordUDSClient` (`core/uds_client.py`): envía tramas UDS servicio `0x22` hacia ECM (`0x7E0`/`0x7E8`) y TCM (`0x7E1`/`0x7E9`) y decodifica los valores físicos aplicando `scale`, `offset` y `signed`.
  - `FordAutoDiscovery` (`core/discovery.py`): carga todos los esquemas JSON en `profiles/` y selecciona el perfil exacto a partir del VIN (`wmi` + `engine_code_pos8`).
- **`profiles/`**:
  - Perfiles JSON por plataforma con `vehicle`, `vin_match`, `network`, `pids` y `ai_safety_guardrails` (límites máximos de EGT, knock retard, lambda WOT, temperatura de aire de carga/transmisión y tablas calibrables).
- **`ai_engine/`**:
  - `DatalogAnalyzer` (`ai_engine/log_analyzer.py`): ingiere listas de muestras o archivos CSV, agrupa por zonas (`idle`, `cruise`, `mid_load`, `high_load_wot`), detecta anomalías (desviación de presión de riel o boost, picos de EGT, knock retard, patinaje de convertidor, sobretemperatura y mezcla pobre en WOT) y genera `prompt_telemetry`.
  - `CalibrationContextBuilder` (`ai_engine/context_builder.py`): ensambla el contexto estructurado listo para el agente de calibración IA.
- **`tests/`**:
  - `MockFordMD1Simulator` (`tests/mock_ecu_md1.py`): responde tramas UDS `0x22` en memoria con un VIN válido de F-250 6.7L Power Stroke 2025 (`1FT7W2BT5SED12345`), estrategia `PC3A-14C204-BXC` y telemetría dinámica realista (RPM, presión de riel, EGT, VGT, boost y temperatura de transmisión).

## Flujo de Ejecución

1. **Transporte**: `main.py` inicia `FordCANTransport` (o arranca `MockFordMD1Simulator` si se pasa `--simulate`).
2. **Identificación UDS**: `FordUDSClient` consulta VIN (`0xF190`) y estrategia (`0xF188`).
3. **Autodescubrimiento**: `FordAutoDiscovery` selecciona el perfil JSON correspondiente en `profiles/`.
4. **Telemetría y Análisis**: Se muestrean los PIDs configurados (o se carga un archivo `--csv`) y `DatalogAnalyzer` calcula estadísticas por zona y anomalías frente a `ai_safety_guardrails`.
5. **Generación de Prompt**: `CalibrationContextBuilder` genera el prompt final de calibración (impreso en consola o exportado con `--export-prompt`).

## Simulación en Escritorio (Sin Camión Conectado)

Instala las dependencias:

```bash
pip install -r requirements.txt
```

Ejecuta la suite completa contra el simulador virtual `MockFordMD1Simulator`:

```bash
python main.py --simulate
```

Opciones útiles:

```bash
# Exportar el prompt de calibración a un archivo Markdown con objetivo personalizado
python main.py --simulate --samples 12 --goal "Reducir EGT en remolque pesado manteniendo par motor" --export-prompt calibration_prompt.md

# Analizar un datalog CSV existente usando el perfil detectado
python main.py --simulate --csv ruta/al/datalog.csv --export-prompt calibration_prompt.md
```
