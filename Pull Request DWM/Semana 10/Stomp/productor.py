"""Productor STOMP de Craft and Beer: publica pedidos de la tienda en la cola del broker.

Cada mensaje representa un pedido (o un aviso libre) y puede viajar en cuatro formatos:

  Texto libre
    python productor.py --formato texto --mensaje "Nueva cocción de Volcán Porter disponible"
  Texto de ancho fijo (contrato de 55 caracteres, ver CONTRATO_FIJO)
    python productor.py --formato fijo --pedido 1042 --cliente "Javiera Soto" --producto P2 --cantidad 6 --total 20940 --estado PAGADO
  XML
    python productor.py --formato xml --pedido 1042 --cliente "Javiera Soto" --producto P2 --cantidad 6 --total 20940 --estado PAGADO
  JSON
    python productor.py --formato json --pedido 1042 --cliente "Javiera Soto" --producto P2 --cantidad 6 --total 20940 --estado PAGADO

Reglas del negocio que se validan ANTES de enviar (las mismas del backend de la Evaluación 2):
  · producto con código del catálogo (P1, P2, …) · cantidad entre 1 y 24 por producto
  · total en pesos chilenos (entero, sin decimales) · estado del ciclo de vida del pedido

Credenciales del broker: --usuario/--clave o variables CB_STOMP_USUARIO / CB_STOMP_CLAVE
(los valores por defecto son los del broker de laboratorio del curso; no usarlos en producción).
"""
import argparse
import json
import os
import re
import sys
import unicodedata
import uuid
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

import stomp

DESTINO = "/queue/craftandbeer.pedidos"
ESTADOS = ("PENDIENTE_PAGO", "PAGADO", "EN_DESPACHO", "ENTREGADO", "ANULADO")
MAX_POR_PRODUCTO = 24            # regla de orders: máximo 24 unidades por producto
# Contrato de ancho fijo (55 caracteres): (campo, ancho)
CONTRATO_FIJO = (("pedido", 6), ("cliente", 20), ("producto", 4), ("cantidad", 2), ("total", 9), ("estado", 14))
LARGO_FIJO = sum(ancho for _, ancho in CONTRATO_FIJO)


def sin_tildes(texto: str) -> str:
    """El formato fijo es ASCII: 'Ñuñoa' -> 'Nunoa', 'José' -> 'Jose'."""
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def validar_pedido(pedido: dict) -> dict:
    """Valida y normaliza un pedido. Lanza ValueError con un mensaje claro si algo no cumple."""
    p = dict(pedido)
    p["pedido"] = str(p["pedido"]).strip()
    if not (p["pedido"].isascii() and p["pedido"].isdigit() and 1 <= len(p["pedido"]) <= 6):
        raise ValueError("--pedido debe ser un número de hasta 6 dígitos")
    p["cliente"] = str(p["cliente"]).strip()
    if not 3 <= len(p["cliente"]) <= 120:
        raise ValueError("--cliente debe tener entre 3 y 120 caracteres")
    p["producto"] = str(p["producto"]).strip().upper()
    if not re.fullmatch(r"P\d{1,3}", p["producto"]):
        raise ValueError("--producto debe ser un código del catálogo, por ejemplo P1 o P12")
    try:
        p["cantidad"] = int(p["cantidad"])
        p["total"] = int(p["total"])
    except (TypeError, ValueError):
        raise ValueError("--cantidad y --total deben ser números enteros (el total va en pesos, sin decimales)")
    if not 1 <= p["cantidad"] <= MAX_POR_PRODUCTO:
        raise ValueError(f"--cantidad debe estar entre 1 y {MAX_POR_PRODUCTO} unidades")
    if not 0 <= p["total"] <= 999_999_999:
        raise ValueError("--total debe estar entre 0 y 999999999 pesos")
    if p["estado"] not in ESTADOS:
        raise ValueError(f"--estado debe ser uno de: {', '.join(ESTADOS)}")
    return p


def construir_mensaje(formato: str, pedido: dict, texto: str) -> tuple[str, str]:
    """Devuelve (cuerpo, content-type) según el formato pedido."""
    if formato == "texto":
        if not texto.strip():
            raise ValueError("--mensaje no puede estar vacío")
        return texto, "text/plain; charset=utf-8"
    pedido = validar_pedido(pedido)
    if formato == "fijo":
        cliente = sin_tildes(pedido["cliente"])
        if len(cliente) > 20:
            raise ValueError("En formato fijo, --cliente admite hasta 20 caracteres")
        valores = {
            "pedido": pedido["pedido"].zfill(6),
            "cliente": f"{cliente:<20}",
            "producto": f"{pedido['producto']:<4}",
            "cantidad": f"{pedido['cantidad']:02d}",
            "total": f"{pedido['total']:09d}",
            "estado": f"{pedido['estado']:<14}",
        }
        registro = "".join(valores[campo] for campo, _ in CONTRATO_FIJO)
        assert len(registro) == LARGO_FIJO
        return registro, "text/plain; charset=us-ascii"
    if formato == "json":
        return json.dumps(pedido, ensure_ascii=False), "application/json; charset=utf-8"
    if formato == "xml":
        raiz = ET.Element("pedido")
        for clave, valor in pedido.items():
            ET.SubElement(raiz, clave).text = str(valor)
        return ET.tostring(raiz, encoding="unicode"), "application/xml; charset=utf-8"
    raise ValueError(f"Formato desconocido: {formato}")


def main():
    parser = argparse.ArgumentParser(description="Productor STOMP de pedidos de Craft and Beer")
    parser.add_argument("--formato", choices=["texto", "fijo", "xml", "json"], required=True)
    parser.add_argument("--mensaje", default="Nueva cocción disponible en Craft and Beer")
    parser.add_argument("--pedido", default="1042", help="número del pedido (hasta 6 dígitos)")
    parser.add_argument("--cliente", default="Javiera Soto")
    parser.add_argument("--producto", default="P2", help="código del catálogo (P1 … P8)")
    parser.add_argument("--cantidad", default="6")
    parser.add_argument("--total", default="20940", help="total en pesos chilenos, sin decimales")
    parser.add_argument("--estado", default="PAGADO", choices=ESTADOS)
    parser.add_argument("--destino", default=DESTINO)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=61613)
    parser.add_argument("--vhost", default="/", help="virtual host STOMP (RabbitMQ usa '/')")
    parser.add_argument("--usuario", default=os.getenv("CB_STOMP_USUARIO", "demo"))
    parser.add_argument("--clave", default=os.getenv("CB_STOMP_CLAVE", "demo123"))
    args = parser.parse_args()

    pedido = {"pedido": args.pedido, "cliente": args.cliente, "producto": args.producto,
              "cantidad": args.cantidad, "total": args.total, "estado": args.estado}
    try:
        cuerpo, mime = construir_mensaje(args.formato, pedido, args.mensaje)
    except ValueError as exc:
        parser.error(str(exc))

    correlacion = uuid.uuid4().hex
    conexion = stomp.Connection12([(args.host, args.port)], vhost=args.vhost)
    try:
        conexion.connect(args.usuario, args.clave, wait=True)
        conexion.send(
            destination=args.destino,
            body=cuerpo,
            headers={
                "content-type": mime,
                "x-formato": args.formato,
                "x-sistema": "craftandbeer-orders",
                "x-correlation-id": correlacion,       # mismo concepto que X-Correlation-Id del API
                "x-emitido": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "persistent": "true",
            },
        )
        print(f"Mensaje enviado a {args.destino} (formato={args.formato}, correlación={correlacion}):\n{cuerpo}")
    except stomp.exception.ConnectFailedException:
        sys.exit(f"No se pudo conectar al broker STOMP en {args.host}:{args.port}")
    finally:
        if conexion.is_connected():
            conexion.disconnect()


if __name__ == "__main__":
    main()
