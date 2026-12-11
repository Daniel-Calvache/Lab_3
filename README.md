# Lab 3: Aplicación IoT cliente-servidor (UDP · TCP · HTTP)

Sistema IoT con tres componentes:

| Componente | Archivo | Función |
|---|---|---|
| **Cliente 1:** sensor IoT simulado | `sensor_client/sensor.py` | Genera temperatura **o** humedad. Envía cada medición por **UDP** y notifica por **TCP** cuando el valor cruza el umbral. |
| **Servidor** | `server/server.py` | Recibe por UDP (5005) y TCP (5006), guarda mediciones y alarmas, y sirve el panel web por **HTTP** (8080). |
| **Cliente 2:** panel web | `server/static/` | Interfaz responsive (PC, tablet, celular) que se actualiza cada 2 s. |

La arquitectura, los formatos de los mensajes, la relación con la teoría de capa de transporte y la guía de Wireshark están en [`docs/arquitectura.md`](docs/arquitectura.md).

## Requisitos

- Python 3.10 o superior. Solo usa la librería estándar, no hay que instalar nada.

## Ejecución

### 1. Servidor
```bash
cd server
python server.py
```
Al arrancar muestra la IP del equipo y las URL, por ejemplo:
```
  Servidor IoT en ejecución
    Mediciones  UDP  192.168.1.10:5005
    Alarmas     TCP  192.168.1.10:5006
    Panel web   HTTP http://192.168.1.10:8080/
```
Opciones: `--udp-port`, `--tcp-port`, `--http-port`, `--host` y `--debug` (muestra también las peticiones HTTP).

### 2. Sensor (en el mismo equipo o en otro de la misma red)
```bash
cd sensor_client
python sensor.py --tipo temperatura --umbral 30 --host 192.168.1.10
python sensor.py --tipo humedad --umbral 65 --host 192.168.1.10 --id humedad-01
```
| Opción | Por defecto | Descripción |
|---|---|---|
| `--tipo` | `temperatura` | `temperatura` o `humedad` (una variable por sensor) |
| `--umbral` | 30 °C / 65 % | Valor a partir del cual se genera la alarma |
| `--intervalo` | 2 | Segundos entre mediciones |
| `--host` | 127.0.0.1 | IP del servidor |
| `--udp-port` / `--tcp-port` | 5005 / 5006 | Puertos del servidor |
| `--id` | automático | Identificador del sensor |
| `--cantidad` | 0 (infinito) | Número de mediciones a enviar |

Se pueden ejecutar varios sensores a la vez con distinto `--id`. El panel muestra una tarjeta por sensor.

### 3. Panel web
Abra en el navegador `http://IP_DEL_SERVIDOR:8080/`. Desde un celular o una tablet, conéctelos a la misma red WiFi que el servidor.

El panel muestra:
- El valor actual, la variable y el umbral configurado de cada sensor.
- El estado de la alarma (NORMAL o ALARMA).
- Una gráfica y una tabla de las últimas mediciones.
- El historial de alarmas con el par de sockets TCP de cada conexión.
- Estadísticas UDP: datagramas recibidos, perdidos y fuera de orden.

### API JSON
| Ruta | Contenido |
|---|---|
| `GET /api/estado` | Estado de cada sensor y totales del servidor |
| `GET /api/mediciones?n=50&sensor_id=...` | Últimas mediciones (máx. 500) |
| `GET /api/alarmas?n=100&sensor_id=...` | Historial de alarmas, la más reciente primero |

## Problemas comunes

- **El celular no abre el panel o el sensor remoto no llega:** el firewall del equipo servidor bloquea los puertos. En Windows, permita Python en redes privadas cuando lo pregunte, o abra 5005/UDP, 5006/TCP y 8080/TCP.
- **"No se pudo abrir un puerto":** otro programa usa ese puerto. Cámbielo, por ejemplo con `--http-port 8081`, y si cambia los puertos UDP o TCP use los mismos valores en el sensor.
- **El sensor muestra `Connection refused` en TCP:** el servidor no está en ejecución o la IP o el puerto no coinciden. Las mediciones UDP no muestran error en este caso porque UDP no recibe confirmación.
- **Los datos se pierden al reiniciar el servidor:** se guardan solo en memoria (últimas 500 mediciones y 500 alarmas).

## Estructura
```
Lab_3/
├── server/
│   ├── server.py          # Arranca los tres servicios en hilos
│   ├── udp_receiver.py    # Recepción UDP de mediciones
│   ├── tcp_receiver.py    # Recepción TCP de alarmas y respuesta ACK
│   ├── http_server.py     # Panel web y API JSON
│   ├── storage.py         # Mediciones, alarmas y estado (thread-safe)
│   ├── protocolo.py       # Validación y formato de los mensajes
│   └── static/            # index.html, styles.css, app.js
├── sensor_client/
│   └── sensor.py          # Sensor IoT simulado
└── docs/
    └── arquitectura.md    # Diagrama, protocolos, Wireshark y netstat
```
