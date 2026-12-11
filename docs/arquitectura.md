# Arquitectura y protocolos

## Diagrama de arquitectura

```mermaid
flowchart LR
    subgraph C1["Cliente 1 · Sensor IoT simulado (sensor.py)"]
        GEN["Generador de valores\n(temperatura o humedad)"]
        UMB{"¿valor cruza\nel umbral?"}
    end

    subgraph SRV["Servidor (server.py)"]
        UDP["Receptor UDP\npuerto 5005"]
        TCP["Receptor TCP\npuerto 5006"]
        STORE[("Gestión de información\nmediciones · alarmas · estado")]
        HTTP["Servidor HTTP\npuerto 8080"]
    end

    subgraph C2["Cliente 2 · Navegador"]
        PC["PC / portátil"]
        TAB["Tablet"]
        CEL["Celular"]
    end

    GEN -- "UDP · datagrama JSON cada N s\n(sin conexión, sin ACK)" --> UDP
    GEN --> UMB
    UMB -- "TCP · ALARMA / NORMALIZADA\n(handshake, ACK de aplicación, FIN)" --> TCP
    UDP --> STORE
    TCP --> STORE
    STORE --> HTTP
    PC & TAB & CEL -- "HTTP GET sobre TCP\n/ y /api/*" --> HTTP
```

Versión en texto:

```
┌──────────────────────┐   UDP  origen: puerto dinámico  →  destino: 5005    ┌──────────────────────────┐
│ Cliente 1            │ ────────────────────────────────────────────────▶   │ Servidor                 │
│ Sensor IoT simulado  │                                                     │  Hilo UDP  (5005/udp)    │
│                      │   TCP  origen: puerto dinámico  →  destino: 5006    │  Hilo TCP  (5006/tcp)    │
│                      │ ◀──────────────────────────────────────────────▶    │  Almacén (Lock)          │
└──────────────────────┘   SYN/SYN-ACK/ACK · ALARMA · ACK · FIN/ACK/FIN/ACK  │  Hilo HTTP (8080/tcp)    │
                                                                             │                          │
┌──────────────────────┐   HTTP (sobre TCP) → destino: 8080                  │                          │
│ Cliente 2: navegador │ ◀──────────────────────────────────────────────▶    │                          │
│ PC · tablet · celular│   GET /  GET /api/estado  /api/mediciones  /api/alarmas                        │
└──────────────────────┘                                                     └──────────────────────────┘
```

| Comunicación       | Protocolo | Puerto servidor | Función                         |
|--------------------|-----------|-----------------|---------------------------------|
| Sensor → Servidor  | UDP       | 5005            | Transmisión periódica de mediciones |
| Sensor → Servidor  | TCP       | 5006            | Notificación de alarmas         |
| Navegador → Servidor | HTTP (TCP) | 8080          | Consulta de información y alarmas |

## Relación con los conceptos de capa de transporte

### Números de puerto
- Los tres puertos del servidor (5005, 5006, 8080) están en el rango de **puertos registrados (1024–49151)**. No necesitan permisos de administrador y no chocan con los puertos bien conocidos (0–1023), como HTTP 80 o DNS 53.
- Un servidor no puede tener dos servicios en el mismo puerto **del mismo protocolo de transporte**. Por eso UDP y TCP usan puertos distintos, aunque técnicamente 5005/udp y 5005/tcp podrían coexistir.
- Los clientes no eligen su puerto de origen. El sistema operativo asigna un **puerto dinámico o efímero** (en Linux suele estar entre 32768 y 60999; el rango IANA es 49152–65535).

### UDP: mediciones periódicas
- **Sin conexión:** `sensor.py` crea un socket `SOCK_DGRAM` y llama a `sendto()`. No hay handshake ni cierre.
- **Mejor esfuerzo:** el servidor no confirma la recepción. Si el servidor está apagado, el sensor sigue enviando sin enterarse.
- **El mismo par de puertos:** el sensor usa un solo socket durante toda la ejecución. Por eso todos los datagramas llevan el mismo puerto de origen, como en la diapositiva *Procesos de cliente UDP*.
- **No hay secuencia ni reordenamiento:** UDP entrega los datagramas en el orden en que llegan y no reenvía los perdidos. La aplicación maneja esto por su cuenta: cada medición lleva un campo `seq`. El servidor (`storage.py`) cuenta los datagramas **perdidos** (saltos en `seq`) y los **fuera de orden** (un `seq` menor al último). El panel muestra ambos contadores.
- **Un datagrama es un mensaje:** UDP conserva los límites del mensaje, así que cada datagrama contiene exactamente un JSON.
- **Justificación:** una medición periódica tolera perder un dato, porque unos segundos después llega otro. A cambio se gana poca sobrecarga: 8 bytes de encabezado UDP frente a 20 o más de TCP.

### TCP: alarmas
- **Orientado a conexión:** `socket.create_connection()` provoca el **handshake de 3 vías** (SYN → SYN-ACK → ACK). En el servidor, `accept()` entrega el socket ya conectado.
- **Entrega confiable:** una alarma no se puede perder. TCP numera los bytes (número de secuencia), los confirma (ACK) y retransmite lo que no se confirma.
- **ACK de aplicación:** además del ACK de TCP, el servidor responde `{"status":"ACK","alarma_id":N}`. Así el sensor sabe que la alarma se *procesó*, además de saber que llegó. Si falla, el sensor reintenta hasta 3 veces.
- **Flujo de bytes:** TCP no conserva límites de mensaje, así que cada JSON termina en `\n` y el servidor lee hasta encontrarlo (`_leer_linea`).
- **Cierre en 4 pasos:** el sensor cierra primero (FIN). El servidor responde ACK, detecta el cierre porque `recv()` devuelve vacío, cierra su lado (FIN) y el sensor responde ACK.
- **Pares de sockets:** cada alarma abre una conexión nueva con un puerto de origen distinto. Un solo puerto de servidor (5006) atiende varias conexiones a la vez, cada una en su propio hilo, y se distinguen por el par `IP_cliente:puerto ↔ IP_servidor:5006`. El historial de alarmas guarda y muestra ese par.

### HTTP
HTTP es un protocolo de capa de aplicación que usa TCP. Cada consulta del navegador abre (o reutiliza) una conexión TCP al puerto 8080.

## Formato de los mensajes

**Medición (UDP, un datagrama):**
```json
{"seq": 42, "sensor_id": "sensor-01", "tipo": "temperatura", "valor": 27.4,
 "unidad": "°C", "umbral": 30.0, "timestamp": "2026-12-11T22:20:18"}
```

**Alarma (TCP, una línea terminada en `\n`):**
```json
{"seq": 57, "sensor_id": "sensor-01", "tipo": "temperatura", "valor": 30.6,
 "unidad": "°C", "umbral": 30.0, "timestamp": "2026-12-11T22:20:48", "evento": "ALARMA"}
```
`evento` es `ALARMA` cuando el valor cruza el umbral hacia arriba y `NORMALIZADA` cuando vuelve a quedar por debajo o igual al umbral. Solo se notifica el cambio de estado, no cada medición que está por encima del umbral.

**Respuesta del servidor (TCP):**
```json
{"status": "ACK", "alarma_id": 1}
{"status": "ERROR", "detalle": "sensor_id inválido"}
```

## Guía de captura con Wireshark

1. Ejecute el servidor y el sensor en **equipos distintos** de la misma red, por ejemplo el servidor en un PC y el sensor en otro. Así el tráfico pasa por la interfaz WiFi o Ethernet.
   - Si todo corre en el mismo equipo, el tráfico va por *loopback*. En Windows hay que capturar en el adaptador **Npcap Loopback Adapter**; en Linux, en `lo`.
2. Inicie la captura en la interfaz correcta y aplique estos filtros:

| Qué mostrar | Filtro de Wireshark |
|---|---|
| Mediciones UDP | `udp.port == 5005` |
| Alarmas TCP (conexión completa) | `tcp.port == 5006` |
| Solo el handshake (SYN y SYN-ACK) | `tcp.port == 5006 && tcp.flags.syn == 1` |
| Solo el cierre (FIN) | `tcp.port == 5006 && tcp.flags.fin == 1` |
| Consultas HTTP del panel | `tcp.port == 8080 && http` |
| Todo el laboratorio | `udp.port == 5005 \|\| tcp.port == 5006 \|\| tcp.port == 8080` |

3. Evidencias recomendadas para el informe:
   - **UDP:** un datagrama con el encabezado expandido (puerto de origen, puerto de destino, longitud y checksum) y la carga JSON. Varios datagramas consecutivos para mostrar que el puerto de origen no cambia y que no hay ACK.
   - **TCP:** clic derecho en un paquete → *Follow* → *TCP Stream* para ver el JSON y el ACK. En la lista de paquetes se ven el SYN, SYN-ACK y ACK, luego PSH-ACK con los datos y el cierre FIN-ACK/ACK. Expanda el encabezado para mostrar los números de secuencia y acuse, los flags y la ventana.
   - **Comparación:** *Statistics* → *Conversations* muestra las conversaciones UDP y TCP con sus pares de sockets. *Statistics* → *Flow Graph* con el filtro `tcp.port == 5006` dibuja el diagrama de la conexión como el de las diapositivas.
4. Para forzar alarmas durante la captura, use un umbral cercano al valor base, por ejemplo `--umbral 25.5` para temperatura.

## Verificación con netstat

Con el servidor en ejecución:

- Windows: `netstat -ano | findstr "5005 5006 8080"`
- Linux/macOS: `netstat -an | grep -E "5005|5006|8080"` o `ss -tuna | grep -E "5005|5006|8080"`

Verá 5006 y 8080 en estado `LISTENING`/`LISTEN` (TCP) y 5005 como UDP sin estado, porque UDP no tiene conexiones. Durante una alarma puede aparecer brevemente una conexión `ESTABLISHED` y, después del cierre, `TIME_WAIT` del lado del sensor.
