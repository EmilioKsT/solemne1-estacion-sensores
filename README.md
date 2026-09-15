# Monitor de sensores - Solemne 1 (Grupo 4)

Interfaz **local** para la estacion de adquisicion del Arduino Uno: lee las filas CSV que el
firmware envia por puerto serial a 1 Hz, las muestra en pantalla en tiempo real y las guarda
en un archivo `.csv` con el formato que exige la rubrica.

Solo registra datos reales leidos del puerto serial. No genera ni completa valores.

No necesita internet ni librerias de terceros en el navegador: el servidor web es el propio
`monitor.py` y los graficos se dibujan con `canvas`.

---

## 1. Requisitos

* Python 3.8 o superior (este equipo tiene 3.13).
* `pyserial` (ya instalado):

```bash
pip install pyserial          # o:  sudo apt install python3-serial
```

* El firmware del informe (seccion 8, "Codigo integrado") cargado en el Arduino Uno. El monitor
  espera exactamente el encabezado que imprime ese sketch:

```
tiempo_s,bpm,distancia_cm,lux,temperatura_c,humedad_pct,movimiento
```

---

## 2. PASO A PASO PARA LA DEFENSA

Se asume que el montaje esta armado y el Arduino conectado por USB.

### Paso 0 - Cerrar el IDE de Arduino

**Cierra el Monitor Serie y el Serial Plotter del IDE.** El puerto serial es de uso exclusivo:
si el IDE lo tiene abierto, `monitor.py` no puede leerlo. (El IDE puede quedar abierto; lo que
no puede quedar abierto es el Monitor Serie.)

### Paso 1 - Comprobar que el sistema ve la placa

```bash
cd ~/Documentos/unab/PMP
python3 monitor.py --listar
```

Debe aparecer un puerto USB. En este equipo la placa es un clon con chip CH340, por eso sale
como `/dev/ttyUSB0` y no como `/dev/ttyACM0` (ambos son validos; el monitor los detecta solos).

### Paso 2 - Levantar el monitor

```bash
./defensa.sh
```

El script revisa todo antes de arrancar (pyserial, que el Arduino este conectado, que nadie
tenga tomado el puerto serial ni el 8000) y despues lanza el monitor. Si algo esta ocupado te
pregunta si lo cierra. Para revisar sin arrancar: `./defensa.sh --check`.

Equivale a `python3 monitor.py`, que tambien sirve si prefieres el comando directo.

En la terminal aparece el recuadro con la direccion y la carpeta de los CSV, y se abre solo el
navegador en `http://127.0.0.1:8000`.

**Deja esa terminal abierta durante toda la prueba.** El registro se detiene si la cierras.

> Al abrirse el puerto, el Arduino se reinicia: espera 3 s en `setup()` y la primera fila llega
> cerca del segundo 4. Es normal que la pantalla diga "Esperando datos" esos primeros segundos.

### Paso 3 - Confirmar que estan llegando datos

En la pagina, arriba a la derecha, debe verse el punto **verde** y "Recibiendo datos del Arduino
a 1 Hz" con el puerto en uso. El contador de filas sube de a uno cada segundo.

### Paso 4 - Demostrar cada sensor (las dos condiciones que pide la rubrica)

Con la interfaz proyectada, provoca los cambios uno por uno. La tarjeta muestra el valor actual
y el `min / max / prom` de la sesion, que es justamente la evidencia de las dos condiciones:

| Sensor | Que hacer frente al profesor | Que se debe ver |
|---|---|---|
| BH1750 (iluminancia) | tapar el sensor con la mano y luego alumbrarlo con el celular | el valor en lux cae y sube; el `min` y el `max` de la tarjeta se separan |
| HY-SRF05 (distancia) | poner un objeto cerca, luego lejos | dos distancias distintas en cm; si no hay eco aparece `SIN ECO` |
| HC-SR501 (movimiento) | quedarse quieto y despues pasar la mano | pasa de `REPOSO` a `ACTIVO` y sube el contador de activaciones |
| DHT11 (temp/humedad) | soplar suavemente cerca del sensor | la humedad sube; recuerda que se actualiza cada 2 s, no cada 1 s |
| Sensor de pulso | apoyar el dedo con presion suave y esperar | el BPM se estabiliza; sin dedo puede quedar en `--` o dar valores erraticos |

Haz clic en cualquier tarjeta para verla en el grafico grande.

### Paso 5 - Juntar los 300 registros

La rubrica exige **minimo 300 registros = 5 minutos continuos a 1 Hz**. La barra de progreso
indica cuantas filas faltan. Conviene hacer todas las demostraciones del Paso 4 dentro de esos
5 minutos, para que los cambios queden dentro del mismo archivo.

Si quieres que la corrida "oficial" empiece limpia, presiona **Nuevo archivo** antes de partir:
cierra el CSV actual y abre uno nuevo desde cero.

### Paso 6 - Cerrar y entregar

1. Cuando la barra diga "Requisito cumplido", presiona **Detener registro** (o deja que siga).
2. En la terminal, `Ctrl+C`. Se imprime la ruta del CSV y cuantas filas quedaron.
3. El archivo esta en `datos/datos_sensores_AAAAMMDD_HHMMSS.csv`. Ese es el que se entrega.

### Opciones de linea de comandos

| Opcion | Para que sirve |
|---|---|
| `--listar` | lista los puertos seriales detectados y termina |
| `--puerto RUTA` | fija el puerto en vez de autodetectarlo, ej. `--puerto /dev/ttyUSB0` |
| `--baudios N` | velocidad serial (por defecto **115200**, la del firmware integrado) |
| `--dir-csv RUTA` | carpeta donde se guardan los CSV (por defecto `./datos`) |
| `--web-port N` | puerto del servidor web local (por defecto 8000) |
| `--sin-registro` | arranca sin grabar; se graba al presionar "Iniciar registro" |
| `--sin-navegador` | no abre el navegador automaticamente |

---

## 3. Que muestra la interfaz

* **Estado de conexion** (arriba a la derecha): puerto en uso y si estan llegando datos.
* **Una tarjeta por sensor**: valor actual, minimo/maximo/promedio de la sesion y grafico
  historico. Clic para verla en el grafico grande.
  * `PULSO` muestra `--` mientras la biblioteca no haya detectado ningun latido (BPM = 0).
  * `DISTANCIA` muestra `SIN ECO` cuando el HY-SRF05 no devuelve eco en 30 ms (el firmware
    escribe `-1` en el CSV). Ese valor no entra en los minimos ni promedios.
  * `MOVIMIENTO` muestra el estado logico del HC-SR501 y cuenta las activaciones 0 -> 1.
* **Ultimas filas enviadas al CSV**: las lineas tal cual salen del puerto serial. Sirve para
  demostrar que lo que se ve en pantalla es exactamente lo que se guarda.
* **Bitacora**: conexion, reinicios del Arduino, archivos creados y detecciones de movimiento.
* **Definicion de columnas**: la tabla de unidades y origen de cada columna que pide el Item 2.3.

---

## 4. El archivo CSV

* Se guarda en `datos/datos_sensores_AAAAMMDD_HHMMSS.csv`.
* Primera fila = nombres de columnas; despues, una fila por ciclo de muestreo (1 Hz).
* Se escriben **solo** las lineas con las 7 columnas numericas. Si llega basura por el puerto
  (arranque, ruido), se descarta y queda anotada en la bitacora: el archivo nunca mezcla
  mensajes con filas de datos.
* Cada fila se vuelca a disco de inmediato: si se desconecta el Arduino a mitad de la prueba,
  no se pierde lo ya registrado.
* Cuando el Arduino se reinicia vuelve a llegar el encabezado; en ese momento el monitor cierra
  el archivo anterior y abre uno nuevo, para que cada corrida quede en su propio archivo.

Botones de la barra superior:

* **Iniciar / Detener registro**: pausa la escritura sin cerrar el programa (la pantalla sigue
  actualizandose).
* **Nuevo archivo**: cierra el CSV actual y empieza otro, por ejemplo para separar dos ensayos.
* **Descargar CSV**: baja una copia del archivo en curso desde el navegador.

---

## 5. Problemas frecuentes

| Sintoma | Causa y solucion |
|---|---|
| "No se encontro ningun puerto serial" | El Arduino no esta conectado o el cable es solo de carga. Revisa con `python3 monitor.py --listar`. |
| "Permission denied" al abrir el puerto | Falta el grupo `dialout`: `sudo usermod -aG dialout $USER` y volver a iniciar sesion. (En este equipo ya esta.) |
| "Device or resource busy" | El Monitor Serie del IDE de Arduino esta abierto en el mismo puerto. Cierralo. |
| Queda en "Esperando datos" mas de 10 s | Revisa que el sketch cargado sea el integrado y que la velocidad sea 115200. |
| Lineas ignoradas en la bitacora | Llego texto que no es una fila CSV de 7 columnas. Es normal en el instante del reinicio del Arduino. |
| Temperatura y humedad repetidas en filas seguidas | Correcto y esperado: el DHT11 se actualiza cada 2 s (0,5 Hz) y el CSV se escribe cada 1 s, asi que dos filas consecutivas pueden usar el mismo ultimo valor valido. |
| `distancia_cm` en `-1` | El ultrasonico no recibio eco en 30 ms: objeto fuera de rango o superficie que dispersa el sonido. |
| El puerto 8000 esta ocupado | `python3 monitor.py --web-port 8080` |

---

## 6. Estructura del proyecto

```
PMP/
├── defensa.sh        # lanzador con chequeos previos (usar este el dia de la defensa)
├── monitor.py        # lectura serial + validacion + escritura CSV + servidor web local
├── firmware/
│   ├── 01_integrado_actual.ino   # el programa que va en la placa (respaldo exacto)
│   └── 02_pulso_individual.ino   # sketch individual del pulso (anexo 12.1)
├── web/
│   ├── index.html    # estructura de la interfaz
│   ├── estilo.css    # estilos (tema oscuro y claro)
│   └── app.js        # graficos en canvas y actualizacion en vivo (SSE)
├── datos/            # CSV generados (uno por corrida)
└── README.md
```

Como funciona por dentro: un hilo lee el puerto serial y valida cada linea; las filas validas se
escriben en el CSV y se envian al navegador por *Server-Sent Events* (`/api/stream`), asi la
pagina se actualiza sola sin recargar. El navegador nunca toca el puerto serial: solo habla con
`monitor.py` por HTTP en `127.0.0.1`.
