# Ford AI Tuning Suite

Suite modular en Python para diagnóstico, telemetría UDS sobre CAN-FD, análisis de datalogs y generación de prompts de calibración asistida por IA con guardrails de seguridad para vehículos Ford (Super Duty Power Stroke, F-150 EcoBoost y F-150 / Mustang Coyote), junto con firmware embebido STM32G474, diseño de hardware (BOM) y compilación automática de ejecutable nativo para Windows.

## Descarga para Windows (`FordAITuningSuite.exe`)

No necesitas instalar Python ni dependencias manualmente para usar la aplicación en Windows x64:

1. **Desde GitHub Releases (recomendado):**
   - Ve a la pestaña **[Releases](https://github.com/djcacho/ford-ai-tuning-suite/releases)** del repositorio.
   - Descarga **`FordAITuningSuite-Windows-x64.zip`** del release más reciente (`latest`).
2. **Desde GitHub Actions (Artifacts):**
   - Ve a la pestaña **[Actions](https://github.com/djcacho/ford-ai-tuning-suite/actions)** y abre la ejecución más reciente de **`Build Windows App (PyInstaller)`**.
   - En la sección **Artifacts**, descarga **`FordAITuningSuite-Windows-x64`**.
3. **Ejecución:**
   - Descomprime `FordAITuningSuite-Windows-x64.zip` en una carpeta.
   - Haz doble clic en **`FordAITuningSuite.exe`** (`desktop_launcher.py` iniciará el servidor local en `127.0.0.1`, abrirá la interfaz en tu navegador y mostrará una ventana de control para cerrar la aplicación de forma segura).

---

## Arquitectura Completa

```text
ford-ai-tuning-suite/
|-- .github/
|   |-- workflows/
|       |-- build_windows_app.yml     # CI/CD en windows-latest: PyInstaller -> .zip -> Artifact + Release
|-- core/
|   |-- transport.py                  # FordCANTransport: capa CAN / CAN-FD sobre python-can
|   |-- stm32_bus.py                  # STM32SerialBus: puente USB CDC binario (72B) hacia VCI STM32G474
|   |-- uds_client.py                 # FordUDSClient: lectura de VIN (0xF190), estrategia (0xF188) y PIDs (0x22)
|   |-- discovery.py                  # FordAutoDiscovery: emparejamiento automático por WMI y código de motor
|-- profiles/
|   |-- super_duty/
|   |   |-- f250_67_powerstroke_md1_2025.json  # F-250 6.7L Power Stroke (Bosch MD1CS006, 10R140)
|   |-- f150/
|   |   |-- f150_35_ecoboost_mg1_2024.json     # F-150 3.5L EcoBoost V6 (Bosch MG1CS036, 10R80)
|   |   |-- f150_50_coyote_mg1_2024.json       # F-150 5.0L Coyote V8 (Bosch MG1CS036, 10R80)
|   |-- mustang/
|       |-- mustang_50_coyote_mg1_2024.json    # Mustang GT / Dark Horse 5.0L Coyote Gen-4
|-- ai_engine/
|   |-- log_analyzer.py               # DatalogAnalyzer: análisis por zonas de RPM y detección de anomalías
|   |-- context_builder.py            # CalibrationContextBuilder: validación, prompts y filtro de deltas
|-- firmware/
|   |-- Core/
|       |-- Inc/
|       |   |-- vci_mux.h             # Definiciones de canales OBD-II y GPIO del multiplexor TMUX1574
|       |   |-- vci_fdcan.h           # Protocolo binario USB CDC (72B) y driver dual FDCAN
|       |-- Src/
|           |-- vci_mux.c             # Control de conmutación HS-CAN (6/14), MS-CAN (3/11) y AUX (12/13)
|           |-- vci_fdcan.c           # TX/RX CAN / CAN-FD con HAL_FDCAN y reenvío por USB CDC
|           |-- usbd_cdc_if_snippet.c # Integración con STM32CubeMX USB_Device (CDC_Receive_FS)
|-- hardware/
|   |-- bom_stm32g4_canfd.csv         # BOM completo listo para JLCPCB / DigiKey (STM32G474 + dual TCAN1044)
|-- tests/
|   |-- mock_ecu_md1.py               # MockFordMD1Simulator: simulador UDS en memoria para F-250 6.7L MD1
|-- app.py                            # Interfaz gráfica web en Streamlit
|-- desktop_launcher.py               # Lanzador nativo de escritorio para Windows / PyInstaller
|-- main.py                           # Orquestador CLI principal (simulación, CAN real, CSV y prompts)
|-- requirements.txt                  # Dependencias Python
```

---

## Módulos y Responsabilidades

- **`core/`**:
  - `FordCANTransport` (`core/transport.py`): gestiona la conexión CAN / CAN-FD y direcciones físicas/funcionales en hardware real (`socketcan`, `stm32`) o bus `virtual`.
  - `STM32SerialBus` (`core/stm32_bus.py`): implementa el protocolo binario de tramas fijas de 72 bytes (`0xAA ... 0x55`) y comandos de control (`0xBB`) por USB CDC hacia la interfaz VCI STM32G474.
  - `FordUDSClient` (`core/uds_client.py`): envía tramas UDS servicio `0x22` hacia ECM (`0x7E0`/`0x7E8`) y TCM (`0x7E1`/`0x7E9`) decodificando valores físicos.
  - `FordAutoDiscovery` (`core/discovery.py`): selecciona el perfil JSON exacto en `profiles/` a partir del VIN.
- **`firmware/` (STM32G474RET6 VCI)**:
  - `vci_mux.h` / `vci_mux.c`: controla el multiplexor analógico `TMUX1574RSVR` para alternar entre **HS-CAN / CAN-FD** (pines OBD-II 6/14), **MS-CAN** (pines 3/11) y **AUX** (pines 12/13).
  - `vci_fdcan.h` / `vci_fdcan.c` y `usbd_cdc_if_snippet.c`: gestiona `FDCAN1`/`FDCAN2` con `HAL_FDCAN` y empaqueta/desempaqueta las tramas USB CDC de 72 bytes compatibles con `core/stm32_bus.py`.
- **`hardware/`**:
  - `bom_stm32g4_canfd.csv`: lista de materiales completa lista para fabricación/ensamblaje en **JLCPCB / DigiKey**, incluyendo `STM32G474RET6`, `2x TCAN1044VDRQ1`, `TMUX1574RSVR`, etapa de alimentación automotriz (`LM53603MQRNLRQ1`, `TPS7B8233QDGNRQ1`, `SMBJ24CA`, `PMEG4050EP`), protección ESD/EMI CAN y USB (`PESD2CANFD24V-UX`, `ACT45B-510-2P-TL003`, `USBLC6-2SC6`), conectores (`J1962M`, `USB4105-GF-A`), cristal de 24 MHz, terminación dividida de `60.4 ohm` y capacitores de desacoplo.
- **`desktop_launcher.py` y `.github/workflows/build_windows_app.yml`**:
  - `desktop_launcher.py`: inicia Streamlit en `127.0.0.1` en un puerto libre (ej. `8501`), resuelve rutas en desarrollo y dentro de paquetes PyInstaller (`sys._MEIPASS`), abre el navegador predeterminado y ofrece una ventana ligera para cerrar la app limpiamente.
  - `.github/workflows/build_windows_app.yml`: compila automáticamente `FordAITuningSuite.exe` en `windows-latest` con PyInstaller en cada `push` a `main` o ejecución manual (`workflow_dispatch`), empaqueta `FordAITuningSuite-Windows-x64.zip` y lo publica en **Actions Artifacts** y **GitHub Releases**.

---

## Ejecución desde código fuente (Desarrollo)

```bash
pip install -r requirements.txt
python desktop_launcher.py
```

O directamente con Streamlit:

```bash
streamlit run app.py
```
