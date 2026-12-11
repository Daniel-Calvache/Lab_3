"""Servicio de recepción UDP: mediciones periódicas del sensor.

UDP es un protocolo sin conexión: no hay handshake ni confirmación. El
servidor solo queda "abierto" en su puerto y procesa cada datagrama que llega
con recvfrom(), que entrega los datos y el socket de origen (IP, puerto).
"""

import logging
import socket
import threading

from protocolo import MensajeInvalido, decodificar, validar_medicion

log = logging.getLogger("UDP")

TAMANO_MAX_DATAGRAMA = 4096


class UDPReceiver(threading.Thread):
    def __init__(self, store, host: str, puerto: int):
        super().__init__(name="udp-receiver", daemon=True)
        self.store = store
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind((host, puerto))
        self.direccion = self.sock.getsockname()

    def run(self):
        log.info("Escuchando datagramas en %s:%d/udp", *self.direccion)
        while True:
            try:
                datos, (ip, puerto) = self.sock.recvfrom(TAMANO_MAX_DATAGRAMA)
            except OSError:
                break  # socket cerrado al apagar el servidor
            origen = f"{ip}:{puerto}"
            try:
                medicion = validar_medicion(decodificar(datos))
            except MensajeInvalido as exc:
                log.warning("Datagrama descartado de %s (%d bytes): %s", origen, len(datos), exc)
                continue

            registro = self.store.registrar_medicion(medicion, origen)
            log.info(
                "%s -> puerto %d  seq=%d  %s=%s %s  (%d bytes)%s",
                origen, self.direccion[1], registro["seq"], registro["tipo"],
                registro["valor"], registro["unidad"], len(datos),
                "" if registro["en_orden"] else "  [FUERA DE ORDEN]",
            )

    def cerrar(self):
        self.sock.close()
