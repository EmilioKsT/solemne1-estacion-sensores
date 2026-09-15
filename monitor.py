#!/usr/bin/env python3
"""
Monitor local de la estacion de sensores  -  Solemne 1 / Grupo 4
CINF1P09 Programacion de Microprocesadores  -  Universidad Andres Bello

Lee las filas CSV que el Arduino Uno emite por puerto serial a 1 Hz
(tiempo_s,bpm,distancia_cm,lux,temperatura_c,humedad_pct,movimiento),
las muestra en una interfaz web local y las guarda en un archivo .csv.

Uso tipico:
    python3 monitor.py                 # autodetecta el puerto y abre el navegador
    python3 monitor.py --listar        # muestra los puertos seriales disponibles
    python3 monitor.py --puerto /dev/ttyUSB0
"""

import argparse
import json
import math
import os
import queue
import sys
import threading
import time
import webbrowser
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

try:
    import serial
    from serial.tools import list_ports
except ImportError:
    serial = None
    list_ports = None

BASE_DIR = Path(__file__).resolve().parent
WEB_DIR = BASE_DIR / "web"

# Definicion de columnas: debe coincidir exactamente con el encabezado del firmware.
COLUMNAS = [
    {"id": "tiempo_s",      "nombre": "Tiempo transcurrido", "unidad": "s",   "tipo": "float"},
    {"id": "bpm",           "nombre": "Frecuencia cardiaca", "unidad": "BPM", "tipo": "int"},
    {"id": "distancia_cm",  "nombre": "Distancia",           "unidad": "cm",  "tipo": "float"},
    {"id": "lux",           "nombre": "Iluminancia",         "unidad": "lx",  "tipo": "float"},
    {"id": "temperatura_c", "nombre": "Temperatura",         "unidad": "C",   "tipo": "float"},
    {"id": "humedad_pct",   "nombre": "Humedad relativa",    "unidad": "%",   "tipo": "float"},
    {"id": "movimiento",    "nombre": "Estado de movimiento","unidad": "0/1", "tipo": "int"},
]
ENCABEZADO = ",".join(c["id"] for c in COLUMNAS)
NUM_COLUMNAS = len(COLUMNAS)
MAX_HISTORIAL = 2000      # muestras conservadas en memoria para los graficos
MAX_EVENTOS = 40
META_OBJETIVO = 300       # registros minimos exigidos por la rubrica


# ----------------------------------------------------------------------------
# Estado compartido entre el hilo serial y el servidor web
# ----------------------------------------------------------------------------
class Estado:
    def __init__(self, dir_csv: Path, auto_registro: bool):
        self.lock = threading.RLock()
        self.dir_csv = dir_csv
        self.registrando = auto_registro
        self.auto_registro = auto_registro

        self.conexion = "iniciando"      # iniciando | buscando | esperando | conectado | error
        self.mensaje = "Iniciando monitor..."
        self.puerto = None

        self.ultima = None               # ultima muestra valida
        self.historial = deque(maxlen=MAX_HISTORIAL)
        self.eventos = deque(maxlen=MAX_EVENTOS)
        self.crudas = deque(maxlen=12)   # ultimas lineas tal cual llegaron

        self.stats = {}
        self.filas_escritas = 0
        self.archivo = None              # Path del CSV activo
        self._fh = None
        self.lineas_descartadas = 0
        self.inicio_sesion = None
        self.activaciones_mov = 0
        self._mov_previo = 0

        self.suscriptores = []           # colas SSE

    # -- difusion SSE ---------------------------------------------------------
    def suscribir(self):
        q = queue.Queue(maxsize=200)
        with self.lock:
            self.suscriptores.append(q)
        return q

    def desuscribir(self, q):
        with self.lock:
            if q in self.suscriptores:
                self.suscriptores.remove(q)

    def emitir(self, tipo, datos):
        mensaje = json.dumps({"tipo": tipo, **datos})
        with self.lock:
            objetivo = list(self.suscriptores)
        for q in objetivo:
            try:
                q.put_nowait(mensaje)
            except queue.Full:
                pass

    # -- estado de conexion ---------------------------------------------------
    def set_conexion(self, conexion, mensaje, puerto=None):
        with self.lock:
            self.conexion = conexion
            self.mensaje = mensaje
            if puerto is not None:
                self.puerto = puerto
        self.emitir("estado", self.resumen_conexion())

    def resumen_conexion(self):
        with self.lock:
            return {
                "conexion": self.conexion,
                "mensaje": self.mensaje,
                "puerto": self.puerto,
            }

    def log(self, texto, clase="info"):
        evento = {
            "hora": datetime.now().strftime("%H:%M:%S"),
            "texto": texto,
            "clase": clase,
        }
        with self.lock:
            self.eventos.appendleft(evento)
        self.emitir("evento", {"evento": evento})

    # -- archivo CSV ----------------------------------------------------------
    def _abrir_archivo(self):
        marca = datetime.now().strftime("%Y%m%d_%H%M%S")
        ruta = self.dir_csv / f"datos_sensores_{marca}.csv"
        fh = ruta.open("w", encoding="utf-8", newline="")
        fh.write(ENCABEZADO + "\n")
        fh.flush()
        self._fh = fh
        self.archivo = ruta
        self.filas_escritas = 0

    def nuevo_archivo(self, motivo=""):
        with self.lock:
            self._cerrar_archivo()
            self._abrir_archivo()
            nombre = self.archivo.name
        self.log(f"Nuevo archivo CSV: {nombre}{(' - ' + motivo) if motivo else ''}", "ok")
        self.emitir("registro", self.resumen_registro())

    def _cerrar_archivo(self):
        if self._fh:
            try:
                self._fh.close()
            except Exception:
                pass
            self._fh = None

    def escribir(self, linea):
        with self.lock:
            if not self.registrando:
                return
            if self._fh is None:
                self._abrir_archivo()
                self.log(f"Registrando en {self.archivo.name}", "ok")
            self._fh.write(linea + "\n")
            self._fh.flush()
            os.fsync(self._fh.fileno())
            self.filas_escritas += 1

    def resumen_registro(self):
        with self.lock:
            return {
                "registrando": self.registrando,
                "archivo": str(self.archivo) if self.archivo else None,
                "nombre_archivo": self.archivo.name if self.archivo else None,
                "filas": self.filas_escritas,
                "meta": META_OBJETIVO,
                "descartadas": self.lineas_descartadas,
            }

    # -- nueva corrida del Arduino -------------------------------------------
    def reiniciar_sesion(self, motivo):
        with self.lock:
            hay_datos = self.filas_escritas > 0
            self.historial.clear()
            self.crudas.clear()
            self.stats = {}
            self.ultima = None
            self.activaciones_mov = 0
            self._mov_previo = 0
            self.inicio_sesion = time.time()
            self.lineas_descartadas = 0
        self.log(motivo, "aviso")
        if self.registrando and hay_datos:
            self.nuevo_archivo("corrida nueva del Arduino")
        else:
            with self.lock:
                self._cerrar_archivo()
                self.archivo = None
                self.filas_escritas = 0
        self.emitir("reinicio", {"registro": self.resumen_registro()})

    # -- muestras -------------------------------------------------------------
    def agregar_muestra(self, muestra, linea_cruda):
        with self.lock:
            if self.inicio_sesion is None:
                self.inicio_sesion = time.time()
            self.ultima = muestra
            self.historial.append(muestra)
            self.crudas.appendleft(linea_cruda)
            for col in COLUMNAS[1:]:
                cid = col["id"]
                valor = muestra[cid]
                if valor is None:
                    continue
                # -1 en distancia_cm es un centinela de "sin eco": no entra en min/max/promedio.
                if cid == "distancia_cm" and valor < 0:
                    continue
                s = self.stats.setdefault(cid, {"min": valor, "max": valor, "n": 0, "suma": 0.0})
                s["min"] = min(s["min"], valor)
                s["max"] = max(s["max"], valor)
                s["n"] += 1
                s["suma"] += valor
            mov = muestra["movimiento"]
            nueva_activacion = mov == 1 and self._mov_previo == 0
            if nueva_activacion:
                self.activaciones_mov += 1
            self._mov_previo = mov
        if nueva_activacion:
            self.log(f"Movimiento detectado (t = {muestra['tiempo_s']:.3f} s)", "mov")
        self.escribir(linea_cruda)
        self.emitir("muestra", {
            "muestra": muestra,
            "cruda": linea_cruda,
            "stats": self.instantanea_stats(),
            "registro": self.resumen_registro(),
            "activaciones": self.activaciones_mov,
        })

    def descartar(self, linea):
        with self.lock:
            self.lineas_descartadas += 1
            n = self.lineas_descartadas
        if n <= 5 and linea:
            self.log(f"Linea ignorada (no es una fila CSV valida): {linea[:60]}", "warn")

    def instantanea_stats(self):
        with self.lock:
            salida = {}
            for cid, s in self.stats.items():
                salida[cid] = {
                    "min": s["min"],
                    "max": s["max"],
                    "prom": (s["suma"] / s["n"]) if s["n"] else None,
                }
            return salida

    def instantanea(self):
        with self.lock:
            return {
                "columnas": COLUMNAS,
                "estado": self.resumen_conexion(),
                "registro": self.resumen_registro(),
                "historial": list(self.historial),
                "eventos": list(self.eventos),
                "crudas": list(self.crudas),
                "stats": self.instantanea_stats(),
                "ultima": self.ultima,
                "activaciones": self.activaciones_mov,
                "encabezado": ENCABEZADO,
            }


# ----------------------------------------------------------------------------
# Analisis de una linea recibida
# ----------------------------------------------------------------------------
def parsear(linea):
    """Devuelve un dict con la muestra o None si la linea no es una fila valida."""
    partes = linea.split(",")
    if len(partes) != NUM_COLUMNAS:
        return None
    muestra = {}
    for col, texto in zip(COLUMNAS, partes):
        texto = texto.strip()
        try:
            valor = float(texto)
        except ValueError:
            return None
        if not math.isfinite(valor):
            return None
        muestra[col["id"]] = int(valor) if col["tipo"] == "int" else valor
    # -1 en la distancia significa "sin eco" dentro de la ventana de 30 ms.
    muestra["sin_eco"] = muestra["distancia_cm"] < 0
    return muestra


# ----------------------------------------------------------------------------
# Hilo de lectura serial
# ----------------------------------------------------------------------------
class LectorSerial(threading.Thread):
    daemon = True

    def __init__(self, estado, puerto, baudios, detener):
        super().__init__(name="serial")
        self.estado = estado
        self.puerto_fijo = puerto
        self.baudios = baudios
        self.detener = detener

    def detectar(self):
        if self.puerto_fijo:
            return self.puerto_fijo
        candidatos = []
        for p in list_ports.comports():
            texto = f"{p.manufacturer or ''} {p.description or ''} {p.product or ''}".lower()
            if "ttyacm" in p.device.lower() or "usbmodem" in p.device.lower():
                puntaje = 3
            elif "ttyusb" in p.device.lower() or "usbserial" in p.device.lower():
                puntaje = 2
            elif p.device.lower().startswith("com"):
                puntaje = 2
            else:
                continue
            if any(k in texto for k in ("arduino", "ch340", "ch341", "cp210", "ftdi", "wch")):
                puntaje += 2
            candidatos.append((puntaje, p.device))
        if not candidatos:
            return None
        candidatos.sort(reverse=True)
        return candidatos[0][1]

    def run(self):
        while not self.detener.is_set():
            puerto = self.detectar()
            if not puerto:
                self.estado.set_conexion(
                    "buscando",
                    "No se encontro ningun puerto serial. Conecta el Arduino por USB.",
                    puerto=None,
                )
                self.detener.wait(2.0)
                continue
            try:
                ser = serial.Serial(puerto, self.baudios, timeout=2)
            except Exception as exc:
                self.estado.set_conexion("error", f"No se pudo abrir {puerto}: {exc}", puerto=puerto)
                self.detener.wait(3.0)
                continue

            self.estado.set_conexion(
                "esperando",
                f"Puerto {puerto} abierto. El Arduino se reinicia y espera 3 s de estabilizacion...",
                puerto=puerto,
            )
            self.estado.reiniciar_sesion(f"Conexion establecida en {puerto} a {self.baudios} baudios")
            try:
                ser.reset_input_buffer()
            except Exception:
                pass

            try:
                while not self.detener.is_set():
                    crudo = ser.readline()
                    if not crudo:
                        continue
                    linea = crudo.decode("utf-8", "replace").strip().lstrip("﻿")
                    if not linea:
                        continue
                    self.procesar(linea)
            except Exception as exc:
                self.estado.set_conexion("error", f"Se perdio la conexion con {puerto}: {exc}")
                self.estado.log("Conexion serial interrumpida. Reintentando...", "warn")
            finally:
                try:
                    ser.close()
                except Exception:
                    pass
            self.detener.wait(2.0)

    def procesar(self, linea):
        if linea.startswith("tiempo_s"):
            self.estado.set_conexion("conectado", "Recibiendo datos del Arduino a 1 Hz.")
            self.estado.reiniciar_sesion("Encabezado CSV recibido: comienza una nueva corrida")
            return
        muestra = parsear(linea)
        if muestra is None:
            self.estado.descartar(linea)
            return
        if self.estado.conexion != "conectado":
            self.estado.set_conexion("conectado", "Recibiendo datos del Arduino a 1 Hz.")
        self.estado.agregar_muestra(muestra, linea)


# ----------------------------------------------------------------------------
# Servidor HTTP + SSE
# ----------------------------------------------------------------------------
def construir_handler(estado):
    class Handler(BaseHTTPRequestHandler):
        server_version = "MonitorSensores/1.0"

        def log_message(self, *args):
            pass  # silencia el log de acceso

        # -- utilidades ------------------------------------------------------
        def responder(self, codigo, cuerpo, tipo="application/json; charset=utf-8", extra=None):
            if isinstance(cuerpo, str):
                cuerpo = cuerpo.encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("Cache-Control", "no-store")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            try:
                self.wfile.write(cuerpo)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def json(self, datos, codigo=200):
            self.responder(codigo, json.dumps(datos, ensure_ascii=False))

        def archivo_estatico(self, nombre):
            tipos = {".html": "text/html; charset=utf-8",
                     ".js": "text/javascript; charset=utf-8",
                     ".css": "text/css; charset=utf-8"}
            ruta = (WEB_DIR / nombre).resolve()
            if not str(ruta).startswith(str(WEB_DIR.resolve())) or not ruta.is_file():
                self.responder(404, "No encontrado", "text/plain; charset=utf-8")
                return
            self.responder(200, ruta.read_bytes(), tipos.get(ruta.suffix, "application/octet-stream"))

        # -- rutas -----------------------------------------------------------
        def do_GET(self):
            ruta = urlparse(self.path).path
            if ruta == "/":
                self.archivo_estatico("index.html")
            elif ruta in ("/app.js", "/estilo.css"):
                self.archivo_estatico(ruta.lstrip("/"))
            elif ruta == "/api/estado":
                self.json(estado.instantanea())
            elif ruta == "/api/stream":
                self.stream()
            elif ruta == "/api/csv":
                self.descargar_csv()
            else:
                self.responder(404, "No encontrado", "text/plain; charset=utf-8")

        def do_POST(self):
            ruta = urlparse(self.path).path
            largo = int(self.headers.get("Content-Length") or 0)
            try:
                cuerpo = json.loads(self.rfile.read(largo) or b"{}")
            except json.JSONDecodeError:
                cuerpo = {}
            if ruta == "/api/registro":
                accion = cuerpo.get("accion")
                if accion == "iniciar":
                    with estado.lock:
                        estado.registrando = True
                    estado.log("Registro iniciado.", "ok")
                elif accion == "detener":
                    with estado.lock:
                        estado.registrando = False
                    estado.log("Registro detenido.", "warn")
                elif accion == "nuevo":
                    with estado.lock:
                        estado.registrando = True
                    estado.nuevo_archivo("solicitado desde la interfaz")
                else:
                    self.json({"error": "accion desconocida"}, 400)
                    return
                estado.emitir("registro", estado.resumen_registro())
                self.json(estado.resumen_registro())
            else:
                self.responder(404, "No encontrado", "text/plain; charset=utf-8")

        def descargar_csv(self):
            with estado.lock:
                ruta = estado.archivo
            if not ruta or not Path(ruta).is_file():
                self.responder(404, "Todavia no hay archivo CSV", "text/plain; charset=utf-8")
                return
            datos = Path(ruta).read_bytes()
            self.responder(200, datos, "text/csv; charset=utf-8",
                           {"Content-Disposition": f'attachment; filename="{Path(ruta).name}"'})

        def stream(self):
            q = estado.suscribir()
            try:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.send_header("X-Accel-Buffering", "no")
                self.end_headers()
                self.wfile.write(b": conectado\n\n")
                self.wfile.flush()
                while True:
                    try:
                        mensaje = q.get(timeout=15)
                    except queue.Empty:
                        self.wfile.write(b": ping\n\n")
                        self.wfile.flush()
                        continue
                    self.wfile.write(b"data: " + mensaje.encode("utf-8") + b"\n\n")
                    self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, ValueError, OSError):
                pass
            finally:
                estado.desuscribir(q)

    return Handler


# ----------------------------------------------------------------------------
def diagnostico(puerto, baudios, segundos=15):
    """Captura unos segundos y dice que sensor esta vivo y cual no."""
    if puerto is None:
        for p in list_ports.comports():
            if es_puerto_usb(p.device):
                puerto = p.device
                break
    if puerto is None:
        print("No se encontro el Arduino. Conectalo por USB.")
        return 1
    print(f"Escuchando {puerto} durante {segundos} s...\n")
    try:
        ser = serial.Serial(puerto, baudios, timeout=3)
    except Exception as exc:
        print(f"No se pudo abrir {puerto}: {exc}")
        print("Si el Monitor Serie del IDE esta abierto, cierralo.")
        return 1
    time.sleep(4.5)                      # reinicio + estabilizacion del sketch
    ser.reset_input_buffer()
    columnas = {c["id"]: [] for c in COLUMNAS}
    t0 = time.time()
    while time.time() - t0 < segundos:
        linea = ser.readline().decode("utf-8", "replace").strip()
        muestra = parsear(linea)
        if muestra:
            for c in COLUMNAS:
                columnas[c["id"]].append(muestra[c["id"]])
    ser.close()

    n = len(columnas["tiempo_s"])
    if n < 3:
        print("No llegaron filas CSV validas. Revisa que este cargado el sketch integrado")
        print("y que la velocidad sea 115200.")
        return 1
    print(f"{n} filas recibidas\n")
    print(f"{'sensor':<26s} {'valores':<22s} {'estado'}")
    print("-" * 78)
    problemas = 0

    def fila(nombre, texto, ok, nota):
        nonlocal problemas
        if not ok:
            problemas += 1
        print(f"{nombre:<26s} {texto:<22s} {'OK  ' if ok else 'REVISAR'} {nota}")

    v = columnas["bpm"]
    if max(v) == 0:
        fila("Pulso (A0)", "todos en 0", True, "normal si nadie tiene el dedo puesto")
    elif len(set(v)) == 1:
        fila("Pulso (A0)", f"congelado en {v[0]}", False, "no detecta latidos nuevos")
    else:
        fila("Pulso (A0)", f"{min(v)} a {max(v)}", True, "")

    v = columnas["distancia_cm"]
    validos = [x for x in v if x >= 0]
    if not validos:
        fila("Distancia (D7/D8)", "siempre sin eco", False, "revisa TRIG/ECHO o apunta a una pared")
    else:
        fila("Distancia (D7/D8)", f"{min(validos):.1f} a {max(validos):.1f} cm", True,
             f"{len(v)-len(validos)} lecturas sin eco")

    v = columnas["lux"]
    fila("Iluminancia (A4/A5)", f"{min(v):.1f} a {max(v):.1f} lx", max(v) > 0,
         "" if max(v) > 0 else "revisa SDA/SCL del BH1750")

    t, h = columnas["temperatura_c"], columnas["humedad_pct"]
    vivo = max(t) > 0 or max(h) > 0
    fila("Temp/Humedad (D4)", f"{max(t):.1f} C / {max(h):.1f} %", vivo,
         "" if vivo else "DHT11 sin lecturas validas: revisa DATA en D4, VCC y GND")

    v = columnas["movimiento"]
    if max(v) == 0:
        fila("Movimiento (D9)", "siempre 0", True, "pasa la mano frente al PIR para confirmar")
    else:
        fila("Movimiento (D9)", f"{v.count(1)} de {len(v)} en 1", True, "")

    print("-" * 78)
    print("Todo listo para la demostracion." if problemas == 0
          else f"{problemas} sensor(es) necesitan revision antes de mostrar.")
    return 0


def es_puerto_usb(dispositivo):
    d = dispositivo.lower()
    return any(k in d for k in ("ttyacm", "ttyusb", "usbmodem", "usbserial")) or d.startswith("com")


def listar_puertos():
    if list_ports is None:
        print("pyserial no esta instalado:  pip install pyserial")
        return
    puertos = list(list_ports.comports())
    usb = [p for p in puertos if es_puerto_usb(p.device)]
    otros = [p for p in puertos if not es_puerto_usb(p.device)]

    print("Puertos USB (el Arduino Uno es uno de estos):")
    if usb:
        for p in usb:
            print(f"  {p.device:18s} {p.description}  [{p.manufacturer or 'sin fabricante'}]")
        print("\n  Uso:  python3 monitor.py --puerto " + usb[0].device)
    else:
        print("  (ninguno)  ->  conecta el Arduino por USB y revisa que el cable transmita datos.")

    if otros:
        print(f"\nOtros {len(otros)} puertos del sistema ({otros[0].device}...): pertenecen al")
        print("chipset de la placa madre, no al Arduino. El monitor los ignora al autodetectar.")


def main():
    ap = argparse.ArgumentParser(description="Monitor local de sensores (Arduino Uno -> web + CSV)")
    ap.add_argument("--puerto", help="puerto serial, por ejemplo /dev/ttyACM0 o COM3")
    ap.add_argument("--baudios", type=int, default=115200, help="velocidad serial (por defecto 115200)")
    ap.add_argument("--host", default="127.0.0.1", help="direccion del servidor web local")
    ap.add_argument("--web-port", type=int, default=8000, help="puerto del servidor web local")
    ap.add_argument("--dir-csv", default=str(BASE_DIR / "datos"), help="carpeta donde se guardan los CSV")
    ap.add_argument("--sin-registro", action="store_true", help="no grabar CSV hasta presionar el boton")
    ap.add_argument("--sin-navegador", action="store_true", help="no abrir el navegador automaticamente")
    ap.add_argument("--listar", action="store_true", help="lista los puertos seriales y termina")
    ap.add_argument("--diagnostico", action="store_true",
                    help="escucha 15 s y dice que sensor esta vivo y cual no")
    args = ap.parse_args()

    if args.listar:
        listar_puertos()
        return 0

    if args.diagnostico:
        if serial is None:
            print("Falta pyserial. Instalalo con:  pip install pyserial")
            return 1
        return diagnostico(args.puerto, args.baudios)

    if serial is None:
        print("Falta pyserial. Instalalo con:  pip install pyserial")
        return 1

    dir_csv = Path(args.dir_csv)
    dir_csv.mkdir(parents=True, exist_ok=True)

    estado = Estado(dir_csv, auto_registro=not args.sin_registro)
    detener = threading.Event()

    # El servidor web se levanta primero: si el puerto esta ocupado, se avisa sin
    # haber tomado antes el puerto serial.
    try:
        servidor = ThreadingHTTPServer((args.host, args.web_port), construir_handler(estado))
    except OSError as exc:
        if getattr(exc, "errno", None) == 98:      # EADDRINUSE
            print(f"\nEl puerto web {args.web_port} ya esta ocupado.")
            print("Casi siempre es otra copia del monitor abierta en otra terminal.")
            print("Soluciones:")
            print("  1) Ve a esa terminal y presiona Ctrl+C, o")
            print(f"  2) usa otro puerto:  python3 monitor.py --web-port {args.web_port + 1}")
            print(f"\nPara ver que proceso lo ocupa:  ss -ltnp | grep :{args.web_port}")
        else:
            print(f"\nNo se pudo iniciar el servidor web en {args.host}:{args.web_port}: {exc}")
        return 1
    servidor.daemon_threads = True

    hilo = LectorSerial(estado, args.puerto, args.baudios, detener)
    hilo.start()
    url = f"http://{args.host}:{args.web_port}"

    print("=" * 62)
    print("  Monitor de sensores  -  Solemne 1 / Grupo 4")
    print("=" * 62)
    print(f"  Interfaz:     {url}")
    print(f"  Carpeta CSV:  {dir_csv}")
    print("  Detener:      Ctrl+C")
    print("=" * 62)

    if not args.sin_navegador:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()

    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nCerrando...")
    finally:
        detener.set()
        servidor.shutdown()
        with estado.lock:
            estado._cerrar_archivo()
            ruta = estado.archivo
            filas = estado.filas_escritas
        if ruta:
            print(f"CSV guardado: {ruta}  ({filas} filas de datos)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
