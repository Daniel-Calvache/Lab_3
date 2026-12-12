"""Cliente 1: simulador de sensor IoT de temperatura o humedad.

- Envía cada medición por UDP al servidor (sin conexión, sin confirmación).
  Se usa un único socket UDP durante toda la ejecución, así que el sistema
  operativo asigna un puerto dinámico de origen y el mismo par de puertos se
  repite en todos los datagramas. Cada medición lleva un número de secuencia
  (seq) para que el servidor detecte datagramas perdidos o fuera de orden, ya
  que UDP no lo hace.
- Cuando el valor CRUZA el umbral hacia arriba, abre una conexión TCP y envía
  una ALARMA. Cuando vuelve a bajar, envía NORMALIZADA. Cada notificación usa
  una conexión nueva: handshake de 3 vías, envío, ACK de aplicación y cierre.

Uso:
    python3 sensor.py --tipo temperatura --umbral 30 --host IP_DEL_SERVIDOR
    python3 sensor.py --tipo humedad --umbral 65 --host IP_DEL_SERVIDOR --intervalo 1
"""

import argparse
import json
import os
import random
import socket
import sys
import time
from datetime import datetime

CONFIG_TIPOS = {
    # base: valor alrededor del cual oscila; minimo/maximo: límites físicos.
    "temperatura": {"unidad": "°C", "base": 25.0, "minimo": -10.0, "maximo": 60.0, "umbral": 30.0},
    "humedad": {"unidad": "%", "base": 60.0, "minimo": 0.0, "maximo": 100.0, "umbral": 65.0},
}

REINTENTOS_TCP = 3
TIMEOUT_TCP = 5  # segundos


class SensorSimulado:
    """Genera valores con deriva aleatoria suave para que crucen el umbral de vez en cuando."""

    def __init__(self, tipo: str, umbral: float):
        cfg = CONFIG_TIPOS[tipo]
        self.minimo, self.maximo = cfg["minimo"], cfg["maximo"]
        self.base = cfg["base"]
        self.umbral = umbral
        self.valor = self.base
        self.tendencia = 0.0

    def leer(self) -> float:
        # La tendencia cambia lentamente y se amortigua; el valor la sigue más ruido.
        self.tendencia = self.tendencia * 0.85 + random.uniform(-0.35, 0.35)
        # Fuerza que lo devuelve al valor base para que no se aleje indefinidamente.
        retorno = (self.base - self.valor) * 0.06
        self.valor += self.tendencia + retorno + random.uniform(-0.3, 0.3)
        self.valor = max(self.minimo, min(self.maximo, self.valor))
        return round(self.valor, 2)


class SensorDemo:
    """Secuencia fija y repetible para la sustentación (sin valores aleatorios).

    Cada ciclo tiene 4 fases, calculadas a partir del umbral:
      1. NORMAL:  'normales' mediciones por debajo del umbral.
      2. SUBIDA:  2 mediciones acercándose al umbral.
      3. ALARMA:  'sobre' mediciones por encima del umbral (la 1.ª dispara la ALARMA).
      4. BAJADA:  2 mediciones de regreso (la 1.ª dispara NORMALIZADA).
    Luego el ciclo se repite, así que cada ciclo produce exactamente una ALARMA
    y una NORMALIZADA.
    """

    # Cuánto se aleja del umbral cada variable (en sus unidades).
    DELTA = {"temperatura": 5.0, "humedad": 10.0}
    # Pequeña oscilación fija para que la fase normal no sea una línea plana.
    ONDULACION = [0.0, 0.15, 0.3, 0.1, -0.15, -0.3, -0.1, 0.2]

    def __init__(self, tipo: str, umbral: float, normales: int = 10, sobre: int = 5):
        cfg = CONFIG_TIPOS[tipo]
        self.minimo, self.maximo = cfg["minimo"], cfg["maximo"]
        d = self.DELTA[tipo]
        self.ciclo = (
            [("NORMAL", umbral - d + self.ONDULACION[i % len(self.ONDULACION)] * d / 5)
             for i in range(normales)]
            + [("SUBIDA", umbral - d * 0.5), ("SUBIDA", umbral - d * 0.2)]
            + [("ALARMA", umbral + d * f)
               for f in self._forma_pico(sobre)]
            + [("BAJADA", umbral - d * 0.3), ("BAJADA", umbral - d * 0.7)]
        )
        self.posicion = 0
        self.fase = "NORMAL"

    @staticmethod
    def _forma_pico(n: int) -> list:
        """Fracciones > 0 que suben y bajan, p. ej. n=5 -> 0.3, 0.6, 0.8, 0.6, 0.3."""
        if n == 1:
            return [0.5]
        return [0.3 + 0.5 * (1 - abs(2 * i / (n - 1) - 1)) for i in range(n)]

    def leer(self) -> float:
        self.fase, valor = self.ciclo[self.posicion % len(self.ciclo)]
        self.posicion += 1
        return round(max(self.minimo, min(self.maximo, valor)), 2)


def enviar_alarma_tcp(host: str, puerto: int, mensaje: dict) -> bool:
    datos = (json.dumps(mensaje, ensure_ascii=False) + "\n").encode("utf-8")
    for intento in range(1, REINTENTOS_TCP + 1):
        try:
            # create_connection realiza el handshake de 3 vías (SYN, SYN-ACK, ACK).
            with socket.create_connection((host, puerto), timeout=TIMEOUT_TCP) as conexion:
                local = "%s:%d" % conexion.getsockname()[:2]
                remoto = "%s:%d" % conexion.getpeername()[:2]
                conexion.sendall(datos)

                respuesta = b""
                while b"\n" not in respuesta:
                    fragmento = conexion.recv(1024)
                    if not fragmento:
                        break
                    respuesta += fragmento
                # Salir del bloque 'with' cierra el socket: el cliente envía FIN.

            r = json.loads(respuesta.split(b"\n", 1)[0] or b"{}")
            if r.get("status") == "ACK":
                print(f"  [TCP] {mensaje['evento']} confirmada por el servidor "
                      f"(alarma #{r.get('alarma_id')})  {local} -> {remoto}")
                return True
            print(f"  [TCP] Respuesta inesperada del servidor: {r}")
            return False
        except (OSError, json.JSONDecodeError) as exc:
            print(f"  [TCP] Intento {intento}/{REINTENTOS_TCP} fallido: {exc}")
            time.sleep(1)
    print("  [TCP] No se pudo notificar la alarma al servidor")
    return False


def main():
    parser = argparse.ArgumentParser(description="Sensor IoT simulado (UDP + TCP)")
    parser.add_argument("--tipo", choices=CONFIG_TIPOS.keys(), default="temperatura")
    parser.add_argument("--umbral", type=float, help="Umbral de alarma (por defecto: 30 °C o 65 %%)")
    parser.add_argument("--intervalo", type=float, default=2.0, help="Segundos entre mediciones")
    parser.add_argument("--host", default="127.0.0.1", help="IP del servidor")
    parser.add_argument("--udp-port", type=int, default=5005)
    parser.add_argument("--tcp-port", type=int, default=5006)
    parser.add_argument("--id", dest="sensor_id",
                        help="Identificador del sensor (debe ser único; por defecto tipo-equipo-PID)")
    parser.add_argument("--cantidad", type=int, default=0, help="Número de mediciones (0 = infinito)")
    demo = parser.add_argument_group("modo demo (secuencia fija para la sustentación)")
    demo.add_argument("--demo", action="store_true",
                      help="Usar valores fijos que superan el umbral cada cierto número de mediciones")
    demo.add_argument("--normales", type=int, default=10,
                      help="Mediciones normales antes de subir al umbral (por defecto 10)")
    demo.add_argument("--sobre", type=int, default=5,
                      help="Mediciones por encima del umbral en cada ciclo (por defecto 5)")
    args = parser.parse_args()

    if args.intervalo <= 0:
        parser.error("--intervalo debe ser mayor que 0")
    if args.normales < 1 or args.sobre < 1:
        parser.error("--normales y --sobre deben ser al menos 1")

    cfg = CONFIG_TIPOS[args.tipo]
    umbral = args.umbral if args.umbral is not None else cfg["umbral"]
    # ID por defecto: variable + equipo + PID. El PID distingue a dos sensores
    # ejecutados en el mismo equipo, para que el servidor no mezcle sus mediciones.
    equipo = socket.gethostname().split(".")[0][:40]
    sensor_id = (args.sensor_id or f"{args.tipo[:4]}-{equipo}-{os.getpid()}")[:64]
    if args.demo:
        sensor = SensorDemo(args.tipo, umbral, args.normales, args.sobre)
    else:
        sensor = SensorSimulado(args.tipo, umbral)

    udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    destino_udp = (args.host, args.udp_port)
    en_alarma = False
    seq = 0

    print(f"Sensor '{sensor_id}' ({args.tipo}) | umbral {umbral} {cfg['unidad']} | "
          f"cada {args.intervalo} s")
    if args.demo:
        primera = args.normales + 3
        print(f"  MODO DEMO: {args.normales} normales, 2 de subida, {args.sobre} sobre el umbral, "
              f"2 de bajada (ciclo de {len(sensor.ciclo)} mediciones)")
        print(f"  Primera ALARMA en la medición {primera}, "
              f"NORMALIZADA en la {primera + args.sobre}")
    print(f"  UDP -> {args.host}:{args.udp_port}   TCP -> {args.host}:{args.tcp_port}")
    print("  Ctrl+C para detener\n")

    try:
        while args.cantidad == 0 or seq < args.cantidad:
            seq += 1
            valor = sensor.leer()
            medicion = {
                "seq": seq,
                "sensor_id": sensor_id,
                "tipo": args.tipo,
                "valor": valor,
                "unidad": cfg["unidad"],
                "umbral": umbral,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            }
            datos = json.dumps(medicion, ensure_ascii=False).encode("utf-8")
            try:
                udp.sendto(datos, destino_udp)
                # El SO asignó un puerto dinámico de origen en el primer sendto().
                puerto_origen = udp.getsockname()[1]
                marca = "  <-- SOBRE EL UMBRAL" if valor > umbral else ""
                if args.demo:
                    marca = f"  [{sensor.fase}]" + marca
                print(f"[UDP] seq={seq:<5} {valor:>7.2f} {cfg['unidad']}  "
                      f"puerto {puerto_origen} -> {args.host}:{args.udp_port}  "
                      f"({len(datos)} bytes){marca}")
            except OSError as exc:
                # UDP no informa si el servidor recibió el datagrama; solo errores locales.
                print(f"[UDP] seq={seq} error al enviar: {exc}")

            # Alarma solo cuando se cruza el umbral (cambio de estado).
            if valor > umbral and not en_alarma:
                en_alarma = True
                print(f"  ¡ALARMA! {valor} {cfg['unidad']} supera el umbral {umbral}")
                enviar_alarma_tcp(args.host, args.tcp_port, {**medicion, "evento": "ALARMA"})
            elif valor <= umbral and en_alarma:
                en_alarma = False
                print(f"  Valor normalizado: {valor} {cfg['unidad']}")
                enviar_alarma_tcp(args.host, args.tcp_port, {**medicion, "evento": "NORMALIZADA"})

            time.sleep(args.intervalo)
    except KeyboardInterrupt:
        print("\nSensor detenido")
    finally:
        udp.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
