# Lab 3: Aplicación IoT cliente-servidor (UDP · TCP · HTTP)

Sistema IoT con tres componentes:

| Componente | Archivo | Función |
|---|---|---|
| **Cliente 1:** sensor IoT simulado | `sensor_client/sensor.py` | Genera temperatura **o** humedad. Envía cada medición por **UDP** y notifica por **TCP** cuando el valor cruza el umbral. |
| **Servidor** | `server/server.py` | Recibe por UDP (5005) y TCP (5006), guarda mediciones y alarmas, y sirve el panel web por **HTTP** (8080). |
| **Cliente 2:** panel web | `server/static/` | Interfaz responsive (PC, tablet, celular) que se actualiza cada 2 s. |

La arquitectura, los formatos de los mensajes, la relación con la teoría de capa de transporte y la guía de Wireshark están en [`docs/arquitectura.md`](docs/arquitectura.md).

Para publicar el servidor en internet con una máquina virtual de Azure, siga [`docs/despliegue_azure.md`](docs/despliegue_azure.md).

## Requisitos

- Python 3.10 o superior. Solo usa la librería estándar, no hay que instalar nada.
- En **Linux y macOS** el comando es `python3`. En **Windows** suele ser `python` o `py`. Los ejemplos usan `python3`.

## Ejecución

### 1. Servidor
```bash
cd server
python3 server.py
```
Al arrancar muestra la IP del equipo, las URL y el comando exacto para el sensor. Por ejemplo, en un equipo con IP `192.168.1.115`:
```
  Servidor IoT en ejecución
    Mediciones  UDP  192.168.1.115:5005
    Alarmas     TCP  192.168.1.115:5006
    Panel web   HTTP http://192.168.1.115:8080/

  Comando para el sensor (desde la carpeta sensor_client):
    python3 sensor.py --tipo temperatura --host 192.168.1.115
```
Opciones: `--udp-port`, `--tcp-port`, `--http-port`, `--host` y `--debug` (muestra también las peticiones HTTP).

### 2. Sensor (en el mismo equipo o en otro de la misma red)
`--host` debe ser **la IP que mostró el servidor al arrancar**. Si el sensor corre en el mismo equipo que el servidor, también sirve `127.0.0.1`, que es el valor por defecto.
```bash
cd sensor_client
python3 sensor.py --tipo temperatura --umbral 30 --host IP_DEL_SERVIDOR
python3 sensor.py --tipo humedad --umbral 65 --host IP_DEL_SERVIDOR --id humedad-01
```
> **Si la IP es incorrecta**, el sensor sigue imprimiendo `[UDP] seq=...` sin errores, pero el panel se queda en 0. UDP no confirma la entrega, así que el emisor no se entera de que nadie recibe los datos. Las alarmas TCP, en cambio, fallan con `No route to host` o `Connection refused`, porque el handshake no se completa.
| Opción | Por defecto | Descripción |
|---|---|---|
| `--tipo` | `temperatura` | `temperatura` o `humedad` (una variable por sensor) |
| `--umbral` | 30 °C / 65 % | Valor a partir del cual se genera la alarma |
| `--intervalo` | 2 | Segundos entre mediciones |
| `--host` | 127.0.0.1 | IP del servidor |
| `--udp-port` / `--tcp-port` | 5005 / 5006 | Puertos del servidor |
| `--id` | `tipo-equipo-PID` | Identificador del sensor. Debe ser único. |
| `--cantidad` | 0 (infinito) | Número de mediciones a enviar |

Se pueden ejecutar varios sensores a la vez, incluso de la misma variable y en el mismo equipo. Cada uno aparece en su propia tarjeta, con sus propias mediciones y gráfica (se elige en el selector de "Últimas mediciones"):
- Sin `--id`, cada ejecución recibe un ID único, por ejemplo `hume-pop-os-48213`. El número final es el PID del proceso.
- Con `--id`, cada sensor debe usar un valor distinto. Si dos sensores usan el mismo `--id`, el servidor muestra un aviso en la terminal, porque sus mediciones se mezclarían.
- Un sensor que lleva más de 15 s sin enviar datos aparece en gris con la etiqueta **SIN DATOS**.

### Modo demo (para la sustentación)
Con `--demo` el sensor no usa valores aleatorios. Sigue una secuencia fija que se repite, calculada a partir del umbral:

| Fase | Mediciones | Temperatura (umbral 30 °C) | Humedad (umbral 65 %) |
|---|---|---|---|
| NORMAL | 1–10 | ≈ 25 °C | ≈ 55 % |
| SUBIDA | 11–12 | 27.5 → 29 °C | 60 → 63 % |
| ALARMA | 13–17 | 31.5 → 34 → 31.5 °C | 68 → 73 → 68 % |
| BAJADA | 18–19 | 28.5 → 26.5 °C | 62 → 58 % |

- La **medición 13** envía la ALARMA por TCP y la **18** envía la NORMALIZADA.
- El ciclo dura 19 mediciones, así que la siguiente alarma llega en la 32, luego en la 51, y así sucesivamente.
- Con el intervalo por defecto de 2 s, la primera alarma aparece a los 26 s.

```bash
# Terminal 1
python3 sensor.py --demo --tipo temperatura --host IP_DEL_SERVIDOR
# Terminal 2
python3 sensor.py --demo --tipo humedad --host IP_DEL_SERVIDOR
```
| Opción | Por defecto | Descripción |
|---|---|---|
| `--normales` | 10 | Mediciones normales antes de subir |
| `--sobre` | 5 | Mediciones por encima del umbral en cada ciclo |

Por ejemplo, `--normales 5 --sobre 3` hace que la primera alarma llegue en la medición 8. Si se cambia `--umbral`, la secuencia se ajusta a ese valor.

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
- **El panel no muestra mediciones y el sensor da `No route to host` o `Connection refused` en TCP:** el `--host` del sensor no es la IP del servidor, o el servidor no está en ejecución. Use la IP que imprime `server.py` al arrancar. Las mediciones UDP no muestran error en este caso porque UDP no recibe confirmación.
- **`python: command not found`:** en Linux y macOS use `python3`.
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
