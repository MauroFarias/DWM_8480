"""Consumidor STOMP de Craft and Beer: lee los pedidos de la cola, los interpreta según su formato
(texto, ancho fijo, XML o JSON), valida las reglas del negocio y confirma cada mensaje.

  · Mensaje válido   -> se muestra y se confirma con ACK.
  · Mensaje inválido -> se informa el motivo y se rechaza con NACK sin reencolar
                        (el broker puede enviarlo a una cola de mensajes fallidos si está configurada).
  · prefetch-count=1 y ack client-individual: un mensaje a la vez, confirmado individualmente.

Uso: python consumidor.py                    (Ctrl+C para salir)
     python consumidor.py --host 127.0.0.1 --port 61613
Credenciales: --usuario/--clave o variables CB_STOMP_USUARIO / CB_STOMP_CLAVE.
"""
import argparse
import json
import os
import re
import time
import xml.etree.ElementTree as ET

import stomp

DESTINO = "/queue/craftandbeer.pedidos"
ESTADOS = ("PENDIENTE_PAGO", "PAGADO", "EN_DESPACHO", "ENTREGADO", "ANULADO")
MAX_POR_PRODUCTO = 24
# Mismo contrato de ancho fijo que el productor (55 caracteres)
CONTRATO_FIJO = (("pedido", 6), ("cliente", 20), ("producto", 4), ("cantidad", 2), ("total", 9), ("estado", 14))
LARGO_FIJO = sum(ancho for _, ancho in CONTRATO_FIJO)
CAMPOS = [campo for campo, _ in CONTRATO_FIJO]


def validar_pedido(p: dict) -> dict:
    """Reglas del negocio sobre un pedido recibido. Lanza ValueError si no se cumplen."""
    faltan = [c for c in CAMPOS if c not in p or p[c] in (None, "")]
    if faltan:
        raise ValueError(f"Faltan campos del pedido: {', '.join(faltan)}")
    pedido = str(p["pedido"]).strip()
    if not (pedido.isascii() and pedido.isdigit() and len(pedido) <= 6):
        raise ValueError(f"Número de pedido inválido: {p['pedido']!r}")
    producto = str(p["producto"]).strip().upper()
    if not re.fullmatch(r"P\d{1,3}", producto):
        raise ValueError(f"Código de producto inválido: {p['producto']!r}")
    try:
        cantidad, total = int(str(p["cantidad"]).strip()), int(str(p["total"]).strip())
    except ValueError:
        raise ValueError("Cantidad y total deben ser enteros")
    if not 1 <= cantidad <= MAX_POR_PRODUCTO:
        raise ValueError(f"Cantidad fuera de rango (1–{MAX_POR_PRODUCTO}): {cantidad}")
    if total < 0:
        raise ValueError("El total no puede ser negativo")
    estado = str(p["estado"]).strip()
    if estado not in ESTADOS:
        raise ValueError(f"Estado desconocido: {estado!r}")
    return {"pedido": int(pedido), "cliente": str(p["cliente"]).strip(), "producto": producto,
            "cantidad": cantidad, "total": total, "estado": estado}


def interpretar(cuerpo: str, headers: dict):
    """Detecta el formato (cabecera x-formato o content-type) y devuelve (formato, contenido)."""
    formato = headers.get("x-formato", "").lower()
    tipo_mime = headers.get("content-type", "").lower()
    if not formato:
        if "application/json" in tipo_mime:
            formato = "json"
        elif "application/xml" in tipo_mime or "text/xml" in tipo_mime:
            formato = "xml"
        else:
            formato = "texto"
    if formato == "texto":
        if not cuerpo.strip():
            raise ValueError("Mensaje de texto vacío")
        return formato, cuerpo
    if formato == "fijo":
        if len(cuerpo) != LARGO_FIJO:
            raise ValueError(f"Registro de ancho fijo inválido: {len(cuerpo)} caracteres, se esperan {LARGO_FIJO}")
        if not cuerpo.isascii():
            raise ValueError("El registro de ancho fijo debe ser ASCII")
        datos, inicio = {}, 0
        for campo, ancho in CONTRATO_FIJO:
            datos[campo] = cuerpo[inicio:inicio + ancho].strip()
            inicio += ancho
        for campo in ("pedido", "cantidad", "total"):
            if not datos[campo].isdigit():
                raise ValueError(f"Campo numérico de ancho fijo inválido: {campo}={datos[campo]!r}")
        return formato, validar_pedido(datos)
    if formato == "json":
        datos = json.loads(cuerpo)
        if not isinstance(datos, dict):
            raise ValueError("El JSON debe ser un objeto con los campos del pedido")
        return formato, validar_pedido(datos)
    if formato == "xml":
        raiz = ET.fromstring(cuerpo)
        if raiz.tag != "pedido":
            raise ValueError("El nodo raíz del XML debe ser <pedido>")
        return formato, validar_pedido({elemento.tag: elemento.text for elemento in raiz})
    raise ValueError(f"Formato no soportado: {formato}")


def clp(n: int) -> str:
    return "$" + f"{n:,}".replace(",", ".")


class Escuchador(stomp.ConnectionListener):
    def __init__(self, conexion):
        self.conexion = conexion

    def on_error(self, frame):
        print(f"ERROR del broker: {frame.body}")

    def on_disconnected(self):
        print("Conexión STOMP cerrada")

    def on_message(self, frame):
        ack_id = frame.headers.get("ack") or frame.headers.get("message-id")
        correlacion = frame.headers.get("x-correlation-id", "-")
        try:
            formato, contenido = interpretar(frame.body, frame.headers)
            print(f"\n[RECIBIDO] formato={formato} · correlación={correlacion}")
            if isinstance(contenido, str):
                print(contenido)
            else:
                print(json.dumps(contenido, ensure_ascii=False, indent=2))
                print(f"→ Pedido N° {contenido['pedido']}: {contenido['cantidad']} × {contenido['producto']} "
                      f"por {clp(contenido['total'])} · estado {contenido['estado']}")
            self.conexion.ack(id=ack_id)
        except Exception as exc:  # JSON/XML mal formado, contrato o regla de negocio
            print(f"\n[MENSAJE NO VÁLIDO] correlación={correlacion} · {exc}")
            self.conexion.nack(id=ack_id, requeue="false")


def main():
    parser = argparse.ArgumentParser(description="Consumidor STOMP de pedidos de Craft and Beer")
    parser.add_argument("--destino", default=DESTINO)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=61613)
    parser.add_argument("--vhost", default="/", help="virtual host STOMP (RabbitMQ usa '/')")
    parser.add_argument("--usuario", default=os.getenv("CB_STOMP_USUARIO", "demo"))
    parser.add_argument("--clave", default=os.getenv("CB_STOMP_CLAVE", "demo123"))
    args = parser.parse_args()

    conexion = stomp.Connection12([(args.host, args.port)], vhost=args.vhost)
    conexion.set_listener("pedidos", Escuchador(conexion))
    try:
        conexion.connect(args.usuario, args.clave, wait=True)
        conexion.subscribe(destination=args.destino, id="lector-pedidos-craftandbeer",
                           ack="client-individual", headers={"prefetch-count": "1"})
        print(f"Escuchando {args.destino}. Presiona Ctrl+C para salir.")
        while conexion.is_connected():
            time.sleep(0.5)
    except stomp.exception.ConnectFailedException:
        print(f"No se pudo conectar al broker STOMP en {args.host}:{args.port}")
    except KeyboardInterrupt:
        print("\nDeteniendo consumidor...")
    finally:
        if conexion.is_connected():
            conexion.disconnect()


if __name__ == "__main__":
    main()
