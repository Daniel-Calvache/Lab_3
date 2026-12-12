"""Gestión de información del servidor.

Guarda en memoria las últimas mediciones, el historial de alarmas y el estado
de cada sensor. Los hilos UDP, TCP y HTTP acceden al mismo tiempo, por eso
todas las operaciones se protegen con un Lock.
"""

import copy
import threading
import time
from collections import deque
from datetime import datetime

VENTANA_DUPLICADO_S = 10


def ahora_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


class DataStore:
    def __init__(self, max_mediciones: int = 500, max_alarmas: int = 500):
        self._lock = threading.Lock()
        self._mediciones = deque(maxlen=max_mediciones)
        self._alarmas = deque(maxlen=max_alarmas)
        self._sensores = {}
        self._ultimo_origen = {}  # sensor_id -> (origen UDP, instante)
        self._siguiente_alarma_id = 1
        self._total_mediciones = 0
        self.inicio = ahora_iso()

    # ------------------------------------------------------------------ util
    def _sensor(self, sensor_id: str) -> dict:
        sensor = self._sensores.get(sensor_id)
        if sensor is None:
            sensor = {
                "sensor_id": sensor_id,
                "tipo": None,
                "unidad": None,
                "umbral": None,
                "ultimo_valor": None,
                "ultima_medicion": None,
                "estado_alarma": "NORMAL",
                "ultima_alarma": None,
                "origen_udp": None,
                "udp": {
                    "recibidos": 0,
                    "perdidos": 0,
                    "fuera_de_orden": 0,
                    "ultimo_seq": None,
                },
            }
            self._sensores[sensor_id] = sensor
        return sensor

    # ------------------------------------------------------------- escritura
    def registrar_medicion(self, m: dict, origen: str) -> dict:
        """Registra una medición UDP y actualiza las estadísticas de secuencia.

        UDP no numera ni reordena los datagramas, por eso el sensor agrega un
        número de secuencia (seq) y aquí se detectan pérdidas y desorden.
        """
        with self._lock:
            sensor = self._sensor(m["sensor_id"])
            stats = sensor["udp"]

            # Un mismo sensor siempre envía desde el mismo socket UDP. Si el ID
            # llega desde otro origen mientras el anterior sigue activo, hay dos
            # clientes usando el mismo --id y sus mediciones se mezclarían.
            ahora = time.monotonic()
            previo = self._ultimo_origen.get(m["sensor_id"])
            id_duplicado = (
                previo is not None and previo[0] != origen
                and ahora - previo[1] < VENTANA_DUPLICADO_S
            )
            self._ultimo_origen[m["sensor_id"]] = (origen, ahora)
            seq = m["seq"]
            ultimo = stats["ultimo_seq"]
            en_orden = True

            if ultimo is None or seq == 1:
                # Primer datagrama, o el sensor se reinició y empezó de nuevo en 1.
                stats["ultimo_seq"] = seq
            elif seq == ultimo + 1:
                stats["ultimo_seq"] = seq
            elif seq > ultimo + 1:
                stats["perdidos"] += seq - ultimo - 1
                stats["ultimo_seq"] = seq
            else:
                # Llegó tarde: antes se contó como perdido, ahora como desordenado.
                en_orden = False
                stats["fuera_de_orden"] += 1
                stats["perdidos"] = max(0, stats["perdidos"] - 1)

            stats["recibidos"] += 1
            self._total_mediciones += 1

            registro = {
                "seq": seq,
                "sensor_id": m["sensor_id"],
                "tipo": m["tipo"],
                "valor": m["valor"],
                "unidad": m["unidad"],
                "umbral": m["umbral"],
                "timestamp_sensor": m.get("timestamp"),
                "recibido": ahora_iso(),
                "origen": origen,
                "en_orden": en_orden,
            }
            if id_duplicado:
                registro["id_duplicado_con"] = previo[0]
            self._mediciones.append(registro)

            if en_orden:
                sensor.update(
                    tipo=m["tipo"],
                    unidad=m["unidad"],
                    umbral=m["umbral"],
                    ultimo_valor=m["valor"],
                    ultima_medicion=registro["recibido"],
                    origen_udp=origen,
                )
            return registro

    def registrar_alarma(self, m: dict, socket_cliente: str, socket_servidor: str) -> dict:
        with self._lock:
            sensor = self._sensor(m["sensor_id"])
            registro = {
                "id": self._siguiente_alarma_id,
                "sensor_id": m["sensor_id"],
                "evento": m["evento"],
                "tipo": m["tipo"],
                "valor": m["valor"],
                "unidad": m["unidad"],
                "umbral": m["umbral"],
                "timestamp_sensor": m.get("timestamp"),
                "recibido": ahora_iso(),
                "socket_cliente": socket_cliente,
                "socket_servidor": socket_servidor,
            }
            self._siguiente_alarma_id += 1
            self._alarmas.append(registro)

            sensor["estado_alarma"] = "ALARMA" if m["evento"] == "ALARMA" else "NORMAL"
            sensor["ultima_alarma"] = registro["recibido"]
            if sensor["tipo"] is None:
                sensor.update(tipo=m["tipo"], unidad=m["unidad"], umbral=m["umbral"])
            return registro

    # ---------------------------------------------------------------- lectura
    def estado(self) -> dict:
        with self._lock:
            return {
                "servidor": {
                    "inicio": self.inicio,
                    "hora": ahora_iso(),
                    "total_mediciones": self._total_mediciones,
                    "total_alarmas": len(self._alarmas),
                },
                "sensores": copy.deepcopy(list(self._sensores.values())),
            }

    def mediciones(self, n: int = 50, sensor_id: str | None = None) -> list:
        with self._lock:
            datos = [m for m in self._mediciones if sensor_id in (None, m["sensor_id"])]
            return copy.deepcopy(datos[-n:])

    def alarmas(self, n: int = 100, sensor_id: str | None = None) -> list:
        with self._lock:
            datos = [a for a in self._alarmas if sensor_id in (None, a["sensor_id"])]
            # Más recientes primero.
            return copy.deepcopy(list(reversed(datos[-n:])))
