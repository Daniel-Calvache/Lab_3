"""Servidor IoT: arranca los servicios UDP, TCP y HTTP en hilos separados.

Uso:
    python3 server.py
    python3 server.py --udp-port 5005 --tcp-port 5006 --http-port 8080 --host 0.0.0.0

Los puertos por defecto están en el rango de puertos registrados (1024-49151),
así no requieren privilegios de administrador y no chocan con puertos bien
conocidos (0-1023). Los clientes usan puertos dinámicos (49152-65535) que les
asigna el sistema operativo.
"""

import argparse
import logging
import socket
import time

from http_server import HTTPService
from storage import DataStore
from tcp_receiver import TCPReceiver
from udp_receiver import UDPReceiver


def ip_local() -> str:
    """IP de la interfaz de red principal (para abrir el panel desde otro equipo)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))  # no envía nada, solo elige la interfaz
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    parser = argparse.ArgumentParser(description="Servidor IoT (UDP + TCP + HTTP)")
    parser.add_argument("--host", default="0.0.0.0", help="Interfaz donde escuchar (0.0.0.0 = todas)")
    parser.add_argument("--udp-port", type=int, default=5005, help="Puerto UDP de mediciones")
    parser.add_argument("--tcp-port", type=int, default=5006, help="Puerto TCP de alarmas")
    parser.add_argument("--http-port", type=int, default=8080, help="Puerto HTTP del panel web")
    parser.add_argument("--debug", action="store_true", help="Mostrar también las peticiones HTTP")
    parser.add_argument(
        "--ip-publica",
        help="IP que se muestra en los comandos del sensor. En la nube (p. ej. AWS EC2) la "
             "máquina solo ve su IP privada, así que aquí se indica la IP pública.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s [%(name)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    store = DataStore()
    try:
        servicios = [
            UDPReceiver(store, args.host, args.udp_port),
            TCPReceiver(store, args.host, args.tcp_port),
            HTTPService(store, args.host, args.http_port),
        ]
    except OSError as exc:
        raise SystemExit(
            f"No se pudo abrir un puerto ({exc}). ¿Otro programa lo está usando? "
            "Cambie el puerto con --udp-port, --tcp-port o --http-port."
        )
    for servicio in servicios:
        servicio.start()

    ip = args.ip_publica or ip_local()
    print()
    print("  Servidor IoT en ejecución")
    print(f"    Mediciones  UDP  {ip}:{args.udp_port}")
    print(f"    Alarmas     TCP  {ip}:{args.tcp_port}")
    print(f"    Panel web   HTTP http://{ip}:{args.http_port}/")
    print()
    print("  Comandos para el sensor (desde la carpeta sensor_client):")
    puertos = ""
    if args.udp_port != 5005 or args.tcp_port != 5006:
        puertos = f" --udp-port {args.udp_port} --tcp-port {args.tcp_port}"
    print("  Variable de Temperatura")
    print(f"    python3 sensor.py --tipo temperatura --host {ip}{puertos}")
    print("  Variable de Humedad")
    print(f"    python3 sensor.py --tipo humedad --host {ip}{puertos}")
    print("  Demo de Temperatura")
    print(f"    python3 sensor.py --demo --tipo temperatura --host {ip}{puertos}")
    print("  Demo de Humedad")
    print(f"    python3 sensor.py --demo --tipo humedad --host {ip}{puertos}")
    print()
    print("  Ctrl+C para detener")
    print()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        logging.getLogger("SERVIDOR").info("Deteniendo servicios...")
        for servicio in servicios:
            servicio.cerrar()


if __name__ == "__main__":
    main()
