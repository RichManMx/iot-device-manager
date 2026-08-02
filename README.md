# IoT Device Manager

[![CI](https://github.com/RichManMx/iot-device-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/RichManMx/iot-device-manager/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-async-009688?logo=fastapi&logoColor=white)
![MongoDB](https://img.shields.io/badge/MongoDB-6.0-47A248?logo=mongodb&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Aplicación asíncrona para administrar dispositivos IoT mediante un dashboard responsive, FastAPI, MongoDB y eventos WebSocket en tiempo real. El proyecto demuestra separación de responsabilidades, validaciones estrictas, operaciones no bloqueantes, pruebas de integración y un despliegue reproducible con Docker.

## Características principales

- Dashboard responsive con temas claro y oscuro, estadísticas y estados de conexión.
- CRUD completo con validaciones estrictas, manejo consistente de errores y nombres únicos.
- Sincronización automática entre ventanas mediante eventos WebSocket.
- Filtros instantáneos, paginación estable y metadatos JSON validados.
- Health check real de MongoDB, índices optimizados y ciclo de vida administrado.
- Imagen Docker multi-stage, usuario sin privilegios y servicios con health checks.
- Suite automatizada con 13 pruebas y smoke test contra MongoDB/WebSocket reales.
- Documentación OpenAPI interactiva mediante Swagger y ReDoc.

## Stack

- Python 3.11+
- FastAPI y Uvicorn
- MongoDB 6 con Motor async
- Pydantic v2 y pydantic-settings
- WebSockets
- HTML, CSS y JavaScript vanilla, sin dependencias ni build frontend
- Pytest, HTTPX y MongoDB simulado para pruebas
- Docker y Docker Compose

## Estructura

```text
app/
├── main.py
├── static/
│   ├── index.html
│   ├── styles.css
│   └── app.js
├── config.py
├── database.py
├── models/device.py
├── routers/devices.py
├── routers/websocket.py
└── services/device_service.py
tests/test_devices.py
scripts/smoke_test.py
```

## Arquitectura

```mermaid
flowchart LR
    Browser[Dashboard web] -->|REST async| API[FastAPI]
    Browser <-->|WebSocket| WS[Connection Manager]
    API --> Service[Device Service]
    Service -->|Motor async| Mongo[(MongoDB)]
    API -->|CRUD event| WS
    Swagger[Swagger / ReDoc] --> API
```

La API separa transporte, validación y persistencia en routers, modelos Pydantic y servicios. MongoDB aplica la unicidad de nombres mediante índice, evitando carreras que una validación previa en aplicación no resolvería por sí sola.

## Ejecutar con Docker

```bash
docker compose up --build
```

También es compatible con `docker-compose up --build` en instalaciones que aún utilizan el binario clásico.

Servicios disponibles:

- Dashboard: http://localhost:8000
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc
- Health check: http://localhost:8000/health
- Información de la API: http://localhost:8000/api-info

## Ejecutar localmente

Requiere Python 3.11+ y MongoDB disponible en `localhost:27017`.

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env
uvicorn app.main:app --reload
```

Linux/macOS:

```bash
source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload
```

## Dashboard web

Abre [http://localhost:8000](http://localhost:8000) para gestionar el inventario visualmente. El panel permite:

- Consultar estadísticas globales y el estado de conexión de la API y WebSocket.
- Filtrar por estado y tipo, recargar datos y navegar con paginación configurable.
- Crear, editar mediante reemplazo completo (`PUT`) y eliminar dispositivos con confirmación.
- Validar `metadata` como JSON antes de enviarla a la API.
- Recibir actualizaciones de estado en tiempo real y reconectar automáticamente el WebSocket.
- Alternar entre tema claro y oscuro; la preferencia se conserva en el navegador.

No requiere instalar paquetes de Node ni compilar recursos. FastAPI sirve directamente los archivos incluidos en `app/static`, que también se copian en la imagen Docker existente.

## API REST

### Crear un dispositivo

```bash
curl -X POST http://localhost:8000/api/v1/devices \
  -H "Content-Type: application/json" \
  -d '{"name":"temperature-01","type":"sensor","location":"Warehouse A","status":"active","metadata":{"unit":"celsius"}}'
```

### Listar y filtrar

```bash
curl "http://localhost:8000/api/v1/devices?status=active&type=sensor&skip=0&limit=20"
```

### Obtener por ID

```bash
curl http://localhost:8000/api/v1/devices/DEVICE_ID
```

### Reemplazar completamente

```bash
curl -X PUT http://localhost:8000/api/v1/devices/DEVICE_ID \
  -H "Content-Type: application/json" \
  -d '{"name":"temperature-01","type":"sensor","location":"Warehouse B","status":"maintenance","metadata":{"unit":"celsius"}}'
```

### Actualizar parcialmente

```bash
curl -X PATCH http://localhost:8000/api/v1/devices/DEVICE_ID \
  -H "Content-Type: application/json" \
  -d '{"status":"inactive"}'
```

### Eliminar

```bash
curl -X DELETE http://localhost:8000/api/v1/devices/DEVICE_ID
```

### Estadísticas

```bash
curl http://localhost:8000/api/v1/devices/stats
```

Respuesta de ejemplo:

```json
{"active": 2, "inactive": 1, "maintenance": 1, "total": 4}
```

## WebSocket

Conexión:

```text
ws://localhost:8000/api/v1/ws/devices
```

Puede probarse con `wscat`:

```bash
npx wscat -c ws://localhost:8000/api/v1/ws/devices
```

Después de cada operación CRUD, todos los clientes conectados reciben `device_created`, `device_updated` o `device_deleted`. Las ediciones emiten siempre el formato compatible:

```json
{
  "event": "device_updated",
  "device_id": "66c48c7b687b702f924fd370",
  "status": "maintenance",
  "timestamp": "2026-08-01T18:30:00+00:00"
}
```

El dashboard escucha los tres eventos y actualiza automáticamente el inventario y las estadísticas. Esto mantiene sincronizadas varias ventanas o equipos abiertos al mismo tiempo; después de una reconexión también recarga los datos para recuperar posibles eventos perdidos.

Los filtros del dashboard son instantáneos: el estado se aplica al seleccionarlo y el tipo utiliza una breve espera mientras se escribe para evitar solicitudes innecesarias. Pulsar Enter aplica el tipo de inmediato.

## Pruebas

```bash
pytest -q
```

Las pruebas automatizadas no requieren una instancia real de MongoDB: utilizan un reemplazo asíncrono en memoria y validan CRUD, errores, filtros, estadísticas, unicidad concurrente y emisión de eventos. El stack Docker permite ejecutar además una prueba manual contra MongoDB real.

Smoke test end-to-end con el stack Docker levantado:

```bash
python scripts/smoke_test.py
```

La prueba abre dos clientes WebSocket simultáneos y confirma que ambos reciben los eventos de creación, actualización y eliminación.

## Calidad y CI

GitHub Actions ejecuta en cada push y pull request:

1. Instalación reproducible de dependencias.
2. Compilación de módulos Python.
3. Validación sintáctica del frontend.
4. Suite completa de Pytest.
5. Validación de Docker Compose y construcción de la imagen.

## Decisiones técnicas

- Índice único en `name` para evitar carreras entre solicitudes concurrentes.
- Índice compuesto en `status` y `type` para los filtros principales.
- IDs inválidos retornan `422`; recursos inexistentes, `404`; nombres duplicados, `409`.
- Los eventos WebSocket se emiten después de operaciones CRUD exitosas; un `PATCH` vacío no genera actividad.
- CORS abierto para esta demostración; debe restringirse por dominio en producción.
- Motor se conserva porque forma parte del stack solicitado; para proyectos nuevos conviene evaluar la API asíncrona oficial de PyMongo.

## Alcance

Este repositorio está preparado como demostración técnica local y single-tenant. Antes de exponerlo públicamente deben añadirse autenticación, autorización, orígenes CORS restringidos y un bus de eventos compartido —por ejemplo Redis— si se ejecutan múltiples réplicas.

## Licencia

Distribuido bajo la [licencia MIT](LICENSE).
