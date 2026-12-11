"""Formato de los mensajes de aplicación que viajan sobre UDP y TCP.

Ambos protocolos transportan JSON codificado en UTF-8:
  - UDP: un datagrama = un mensaje JSON (UDP conserva los límites del mensaje).
  - TCP: TCP es un flujo de bytes sin límites de mensaje, así que cada mensaje
    JSON termina con un salto de línea '\n' para que el receptor sepa dónde acaba.
"""

import json

TIPOS_VALIDOS = {"temperatura", "humedad"}
EVENTOS_VALIDOS = {"ALARMA", "NORMALIZADA"}


class MensajeInvalido(ValueError):
    pass


def _es_numero(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def decodificar(datos: bytes) -> dict:
    try:
        mensaje = json.loads(datos.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise MensajeInvalido(f"JSON inválido: {exc}") from exc
    if not isinstance(mensaje, dict):
        raise MensajeInvalido("El mensaje debe ser un objeto JSON")
    return mensaje


def _validar_comunes(m: dict):
    sensor_id = m.get("sensor_id")
    if not isinstance(sensor_id, str) or not 0 < len(sensor_id) <= 64:
        raise MensajeInvalido("sensor_id inválido")
    if m.get("tipo") not in TIPOS_VALIDOS:
        raise MensajeInvalido("tipo debe ser 'temperatura' o 'humedad'")
    if not _es_numero(m.get("valor")):
        raise MensajeInvalido("valor debe ser numérico")
    if not _es_numero(m.get("umbral")):
        raise MensajeInvalido("umbral debe ser numérico")
    if not isinstance(m.get("unidad"), str):
        raise MensajeInvalido("unidad inválida")


def validar_medicion(m: dict) -> dict:
    """Medición periódica enviada por UDP."""
    _validar_comunes(m)
    seq = m.get("seq")
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 1:
        raise MensajeInvalido("seq debe ser un entero >= 1")
    return m


def validar_alarma(m: dict) -> dict:
    """Notificación de alarma enviada por TCP."""
    _validar_comunes(m)
    if m.get("evento") not in EVENTOS_VALIDOS:
        raise MensajeInvalido("evento debe ser 'ALARMA' o 'NORMALIZADA'")
    return m


def codificar_linea(mensaje: dict) -> bytes:
    return (json.dumps(mensaje, ensure_ascii=False) + "\n").encode("utf-8")
