# Ford AI Tuning Suite

Suite modular en Python para diagnóstico, telemetría UDS sobre CAN-FD y optimización asistida por IA con guardrails de seguridad para vehículos Ford.

## Arquitectura Modular

- **`profiles/`**: Esquemas JSON por plataforma y tren motriz (ej. `profiles/super_duty/f250_67_powerstroke_md1_2025.json`) con configuración de red `CAN_FD`, PIDs de ECM/TCM y límites de seguridad (`ai_safety_guardrails`).
- **`core/uds_client.py`**: Cliente UDS (`FordUDSClient`) para lectura de DIDs mediante el servicio `0x22` y decodificación de PIDs a unidades de ingeniería.
- **`core/discovery.py`**: Autodescubrimiento (`FordAutoDiscovery`) mediante lectura de VIN (`0xF190`) y estrategia de calibración (`0xF188`) para cargar el perfil adecuado.
- **`main.py`**: Flujo principal de inicialización de sesión y validación de guardrails.
- **`requirements.txt`**: Dependencias base (`python-can`, `can-isotp`, `pydantic`).
