"""Pruebas de cite-check. Ninguna usa la red: importar este paquete la bloquea."""
import socket


class RedProhibida(BaseException):
    """No hereda de Exception a propósito: el programa captura Exception al bajar algo y
    reintenta, así que una llamada accidental pasaría sin que la prueba fallara."""


def _bloqueada(*args, **kwargs):
    raise RedProhibida("una prueba intentó usar la red")


socket.create_connection = _bloqueada
socket.getaddrinfo = _bloqueada
socket.socket.connect = _bloqueada
socket.socket.connect_ex = _bloqueada
