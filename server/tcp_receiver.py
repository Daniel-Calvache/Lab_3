"""Servicio de recepción TCP: notificaciones de alarma.

TCP es orientado a conexión. El ciclo de cada alarma es:
  1. El sensor abre la conexión (handshake de 3 vías: SYN, SYN-ACK, ACK).
     El sistema operativo lo completa y accept() entrega el socket conectado.
  2. El sensor envía el mensaje JSON terminado en '\n'.
  3. El servidor responde con una confirmación de aplicación {"status": "ACK"}.
  4. El sensor cierra primero (FIN). El servidor detecta el cierre cuando recv()
     devuelve b'' y cierra su lado (FIN), completando la finalización en 4 pasos.

Un solo puerto de servidor atiende varias conexiones a la vez. Cada una se
distingue por su par de sockets (IP:puerto cliente <-> IP:puerto servidor).
"""

import logging
import socket
import threading

from protocolo import MensajeInvalido, codificar_linea, decodificar, validar_alarma

log = logging.getLogger("TCP")

TAMANO_MAX_MENSAJE = 4096
TIMEOUT_CONEXION = 10  # segundos


class TCPReceiver(threading.Thread):
    def __init__(self, store, host: str, puerto: int):
        super().__init__(name="tcp-receiver", daemon=True)
        self.store = store
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, puerto))
        self.sock.listen(16)
        self.direccion = self.sock.getsockname()

    def run(self):
        log.info("Esperando conexiones en %s:%d/tcp", *self.direccion)
        while True:
            try:
                conexion, _ = self.sock.accept()
            except OSError:
                break  # socket cerrado al apagar el servidor
            threading.Thread(
                target=self._atender, args=(conexion,), name="tcp-conexion", daemon=True
            ).start()

    def _atender(self, conexion: socket.socket):
        ip_c, puerto_c = conexion.getpeername()[:2]
        ip_s, puerto_s = conexion.getsockname()[:2]
        socket_cliente = f"{ip_c}:{puerto_c}"
        socket_servidor = f"{ip_s}:{puerto_s}"
        log.info("Conexión establecida  %s <-> %s", socket_cliente, socket_servidor)

        with conexion:
            conexion.settimeout(TIMEOUT_CONEXION)
            try:
                linea = self._leer_linea(conexion)
                alarma = validar_alarma(decodificar(linea))
                registro = self.store.registrar_alarma(alarma, socket_cliente, socket_servidor)
                conexion.sendall(codificar_linea({"status": "ACK", "alarma_id": registro["id"]}))
                log.warning(
                    "%s #%d de %s: %s=%s %s (umbral %s)",
                    registro["evento"], registro["id"], registro["sensor_id"],
                    registro["tipo"], registro["valor"], registro["unidad"], registro["umbral"],
                )
                # Esperar a que el cliente cierre primero (FIN del cliente).
                while conexion.recv(TAMANO_MAX_MENSAJE):
                    pass
            except MensajeInvalido as exc:
                log.warning("Mensaje inválido de %s: %s", socket_cliente, exc)
                self._enviar_error(conexion, str(exc))
            except socket.timeout:
                log.warning("Tiempo de espera agotado con %s", socket_cliente)
            except OSError as exc:
                log.warning("Error de conexión con %s: %s", socket_cliente, exc)
        log.info("Conexión cerrada      %s <-> %s", socket_cliente, socket_servidor)

    @staticmethod
    def _leer_linea(conexion: socket.socket) -> bytes:
        """TCP entrega un flujo de bytes: se acumula hasta encontrar '\n'."""
        buffer = b""
        while b"\n" not in buffer:
            fragmento = conexion.recv(1024)
            if not fragmento:
                break
            buffer += fragmento
            if len(buffer) > TAMANO_MAX_MENSAJE:
                raise MensajeInvalido("Mensaje demasiado grande")
        if not buffer.strip():
            raise MensajeInvalido("Conexión cerrada sin datos")
        return buffer.split(b"\n", 1)[0]

    @staticmethod
    def _enviar_error(conexion: socket.socket, detalle: str):
        try:
            conexion.sendall(codificar_linea({"status": "ERROR", "detalle": detalle}))
        except OSError:
            pass

    def cerrar(self):
        self.sock.close()
