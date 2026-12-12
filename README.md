<p align="center"><img src="docs/img/banner.png" alt="Calandria Base: mesh, LoRa, web" width="100%"/></p>

**Un cliente web para el nodo base de una red Meshtastic: lo dejás conectado a una PC y tenés el chat, el
mapa, los nodos, el grupo y un bot de IA local en el navegador, desde la PC o desde el celular.**

Versión **0.2.4** (alpha) | Windows o Mac | *powered by Meshtastic®*

[![Bajar](https://img.shields.io/badge/bajar-ZIP-2ea44f)](https://github.com/proto-hommer/calandria-base/archive/refs/heads/main.zip)

**Enchufás el nodo a la PC (por USB o Bluetooth), hacés doble clic en `iniciar` y abrís la página.**
El USB es lo más firme; el Bluetooth de la base es **experimental** (ver Opciones).

**¿Nuevo en esto?** Qué es LoRa, una red mesh y Meshtastic, y qué te hace falta, está explicado desde cero en
[Si recién llegás](https://github.com/proto-hommer/calandriapp#en-dos-minutos), en el repo de CalandriApp.

<p align="center">
  <img src="docs/img/intro-nodos.png" alt="Intro: se escanea el relieve y aparecen los nodos" width="32%"/>
  &nbsp;
  <img src="docs/img/intro-calandria.png" alt="Intro: los nodos forman la calandria" width="32%"/>
  &nbsp;
  <img src="docs/img/entrar.png" alt="Entrar con usuario o sin usuario" width="24%"/>
</p>
<p align="center"><i>La intro (la misma de CalandriApp) y la pantalla para entrar desde otro aparato: con usuario, o sin usuario como cliente común.</i></p>

> Las capturas son del **modo demo** (`python -m base --demo`): una salida de campo inventada en el valle de
> Calamuchita, con la base fija en Los Reartes y un grupo repartido entre el sendero, la cumbre y Villa
> General Belgrano. Es el mismo escenario de las capturas de CalandriApp. Ninguna posición es de nadie real.

* * *

<a id="que-es-esto"></a>
<p><img src="docs/img/titulos/que-es-esto.png" alt="Qué es esto" width="100%"/></p>

Un nodo Meshtastic se maneja desde el celular por Bluetooth. Pero un nodo que queda **fijo** (en una casa,
en un techo, en la oficina) está mejor atendido por una **PC**: siempre conectada, guardando todo lo que
pasa por la red, con pantalla grande y con fuerza para correr un modelo de IA.

Calandria Base es eso: un programa que corre en la PC, queda conectado al nodo y arma una **página web**
con todo lo de [CalandriApp](https://github.com/proto-hommer/calandriapp), con la misma identidad: los
mismos colores (cian = la base, naranja = lo que pide atención, violeta = ajenos que repiten), las mismas
formas de nodo, las barras de señal y el mapa oscuro. Anda con **cualquier** nodo Meshtastic, no solo con
los Calandria.

<p><img src="docs/img/titulos/s-mensajes.png" alt="Mensajes" height="26"/></p>

El canal del grupo, el público y los privados, con historial guardado en la PC (al abrir la página ves lo
que pasó mientras no mirabas). Cada mensaje tuyo dice si llegó: `enviando…`, `✓ salió`, `✓ repetido`,
`✓✓ entregado` o por qué no llegó. Doble clic en un mensaje para responderlo, clic en un nombre para
escribirle en privado, y arriba del cuadro los **mensajes rápidos** del nodo. El contador avisa cuando el
mensaje no entra en un paquete (200 bytes; los acentos cuentan doble).

<p align="center"><img src="docs/img/mensajes.png" alt="El chat del grupo durante la salida" width="90%"/></p>

<p><img src="docs/img/titulos/s-nodos-y-mapa.png" alt="Nodos y mapa" height="26"/></p>

La lista de nodos como en la app: primero **el grupo** (perdidos con el anillo cortado naranja), después
**repetidores y otros**, con saltos, señal y batería. En el mapa, las herramientas de siempre:
**TODO** (ver todos), **RAS** (rastros de 24 h), **MED** (lo medido de verdad: cada paquete que llegó
directo, pintado donde estaba el otro, de "al límite" a "fuerte") y **REP** (mostrar u ocultar los ajenos).
Se ven los waypoints del grupo, y con **clic derecho** (o mantener apretado en el celular) se crea uno.

<p align="center"><img src="docs/img/nodos-y-bot.png" alt="El grupo en la lista de nodos y el panel Preguntale al bot" width="90%"/></p>
<p align="center"><img src="docs/img/medido.png" alt="RAS y MED: los rastros del día y lo medido de verdad" width="90%"/></p>
<p align="center"><i>Arriba, el grupo en el mapa y una duda al bot. Abajo, con <b>RAS</b> y <b>MED</b>: los rastros del día y, en puntos, cada paquete que la base oyó directo de Ana mientras caminaba (de amarillo = fuerte a naranja = al límite).</i></p>

<p><img src="docs/img/titulos/s-la-ficha-de-un-nodo.png" alt="La ficha de un nodo" height="26"/></p>

Tocando un nodo: cuándo se lo oyó, el enlace con sus barras y la distancia desde la base. **Mensaje**,
**Trazar ruta** (como el MK1: la ida y la vuelta con el SNR de cada salto, cómo es el enlace y cuál es el
salto más débil) y **Más**: batería, SNR, rastro, ★ favorito, pedir datos y olvidar. **Ocultar 1 min**
lo saca del mapa un minuto, para que no tape lo que querés mostrar.

<p><img src="docs/img/titulos/s-alcance-y-perfil-del-terreno.png" alt="Alcance y perfil del terreno" height="26"/></p>

Las mismas cuentas que la app. Se carga la **antena** de cada nodo (ganancia, altura, cable, potencia);
**Ver alcance** pinta la señal que le llegaría a uno de mano en 25 km alrededor, con el relieve, el monte y
la ciudad; y **Perfil** muestra el corte del terreno entre la base y el nodo, con la línea de vista, la
zona de Fresnel, el margen y si el enlace **pasa**. El relieve (SRTM) y el monte y la ciudad
([calandria-datos](https://github.com/proto-hommer/calandria-datos)) se bajan solos la primera vez.
La antena de la base se le pasa al grupo por el canal privado, y las que cargan los demás en CalandriApp o en
su base llegan solas ("la cargó su dueño"); lo cargado a mano acá les gana. Si el perfil usa una antena de
la base supuesta, el botón **Cargar la antena de la base** abre el formulario y vuelve al perfil.

<p align="center">
  <img src="docs/img/ficha.png" alt="Ficha de un nodo con Trazar ruta" width="52%"/>
  &nbsp;
  <img src="docs/img/perfil.png" alt="Perfil del terreno entre la base y un nodo" width="41%"/>
</p>
<p align="center"><img src="docs/img/alcance.png" alt="Ver alcance: la señal de la base en 25 km, con el relieve" width="90%"/></p>
<p align="center"><i>Sofi está en la cumbre, a 18 km: el perfil muestra que el cerro tapa la línea de vista, y por eso le llega
en 3 saltos (Trazar ruta muestra cuáles). Abajo, el alcance de la base: las sombras rectas son los cerros que
tapan.</i></p>

<p><img src="docs/img/titulos/s-el-grupo-y-la-base.png" alt="El grupo y la base" height="26"/></p>

La pestaña **Grupo** es la de la app: el QR y el link para que se sumen (con CalandriApp o la oficial),
los canales y la radio, y unirse con un link, crear un grupo nuevo o cambiarle el nombre. Abajo, **la
base**: su nombre, su rol, los saltos, la potencia, cada cuánto manda su posición y su ficha, y
**reiniciarla**.

**Varios grupos a la vez**, como en CalandriApp 2.4: la base puede estar, por ejemplo, en el grupo de
la familia y en el del trabajo. Cada grupo tiene su QR (solo ese grupo), sus miembros y su chat; al pegar
el link de otro grupo se elige **sumarlo** o reemplazar todo, y al crear un waypoint, para qué grupo es.
Todos usan la misma radio (región, modo y slot), y la posición automática sale solo por el **principal**:
a los demás se la mandás con **Mandar la posición de la base**.

<p align="center"><img src="docs/img/grupo.png" alt="La base y su configuración" width="50%"/></p>

<p><img src="docs/img/titulos/s-el-bot.png" alt="El bot" height="26"/></p>

Un modelo de IA que corre **en la PC** (con [Ollama](https://ollama.com), sin nube) y contesta por radio.
Para cada lugar (privados, grupo, público) elegís si contesta **siempre**, **si lo nombran**, **solo
pruebas de señal** o **nunca**. Las pruebas de señal son para quien estrena un nodo o cambia la antena:
si escribe "probando", "test" o "¿me oyen?", el bot le contesta cómo lo oyó la base ("MC1B te oye
directo: SNR 5,8 dB, RSSI −13 dBm"), sin IA. Además, **Preguntale al bot** (abajo a la izquierda) y la
página del asistente son un chat con el modelo para dudas, que no sale por la radio.

<p align="center">
  <img src="docs/img/bot.png" alt="La configuración del bot" width="45%"/>
  &nbsp;
  <img src="docs/img/asistente.png" alt="La página del asistente" width="45%"/>
</p>

Cada respuesta por radio ocupa el aire de toda la zona, así que tiene topes: contesta corto (menos de 200
bytes), una vez por persona cada 20 s, 6 por minuto y 2 en el público; nunca le contesta a un nodo con
"bot" en el nombre (para que dos bots no se respondan para siempre) e ignora lo que el nodo tenía guardado
al conectarse.

**Vlad (opcional).** Si en la PC tenés a Vlad, un asistente propio, puede contestarles él a **tus** nodos
en vez del bot: siempre por mensaje privado, y en el grupo cuando el mensaje dice "vlad". A los demás les
sigue contestando el bot, con los mismos topes. Se prende aparte, en **Bot → Vlad**, donde ponés su
dirección, su token y tildás tus nodos; viene apagado. Si Vlad no contesta, responde el bot con "(Vlad no está)".

**Panel del Calandria MK3.** Si el nodo de la base es un Calandria MK3, la base hace de puente entre su
pantalla y un programa de la misma PC (Vlad): le pasa lo que hay que mostrar y le devuelve lo que pasa en la
perilla. La base no decide nada, solo transporta. Arriba dice "panel MK3" cuando lo reconoce.

<p><img src="docs/img/titulos/s-entrar-y-usuarios.png" alt="Entrar y usuarios" height="26"/></p>

Desde la PC de la base se entra directo. Desde otro aparato, después de la intro:

| Cómo entrás | Qué ves |
|---|---|
| **Sin usuario** | El cliente común: mensajes, mapa, nodos y grupo. Sin IA, sin cambiar la configuración y sin el QR del grupo (lleva su clave). |
| **Cliente + bot** | Lo mismo, más el bot de IA. |
| **Administra la base** | Como estar en la PC de la base. |

El usuario **base** entra con la clave de `data/clave.txt`; los demás se agregan en **Bot → Usuarios**.
Las contraseñas se guardan cifradas (PBKDF2).

* * *

<a id="descargar-e-instalar"></a>
<p><img src="docs/img/titulos/descargar-e-instalar.png" alt="Descargar e instalar" width="100%"/></p>

Hace falta una PC que quede prendida al lado del nodo, [Python](https://www.python.org/downloads/) 3.11
o más nuevo, y (para el bot) [Ollama](https://ollama.com).

<p><img src="docs/img/titulos/s-en-windows.png" alt="En Windows" height="26"/></p>

1. Bajá el [ZIP](https://github.com/proto-hommer/calandria-base/archive/refs/heads/main.zip) y descomprimilo.
2. En esa carpeta: `python -m venv .venv` y `.venv\Scripts\pip install -r requirements.txt`.
3. Enchufá el nodo por USB y hacé doble clic en **`iniciar.bat`**. Se abre la página.
4. La primera vez Windows pregunta si deja pasar a Python por la red: aceptá solo **redes privadas**.

<p><img src="docs/img/titulos/s-en-una-mac.png" alt="En una Mac" height="26"/></p>

1. Instalá **Python 3** desde https://www.python.org/downloads/ (el instalador oficial).
2. Bajá el [ZIP](https://github.com/proto-hommer/calandria-base/archive/refs/heads/main.zip) y descomprimilo.
3. Si el nodo va por **Bluetooth**: emparejalo antes desde **Ajustes del Sistema → Bluetooth** (PIN 123456 o
   el de su pantalla) y escribí su nombre (el que muestra la Mac) en un archivo `nodo-bluetooth.txt` dentro
   de la carpeta. Si va por **USB**, no hace falta nada.
4. Doble clic en **`iniciar.command`**. La primera vez arma todo y tarda unos minutos.
   - Si dice que es "de un desarrollador no identificado": clic derecho → **Abrir** → **Abrir** (una sola vez).
   - Aceptá el permiso de **Bluetooth** y el de **conexiones entrantes**.

<p><img src="docs/img/titulos/s-el-bot-y-ollama.png" alt="El bot y Ollama" height="26"/></p>

Bajá [Ollama](https://ollama.com) y el modelo: `ollama pull nemotron-3.5-bolt:e4b` (unos 8 GB; con una
placa de video de 8 GB o más, o una Mac con chip Apple y 16 GB, contesta en menos de un segundo). Entiende
las pruebas de radio ("¿me copian?") y contesta con voseo.
Ollama queda solo en la PC (`127.0.0.1`, como viene): no hace falta abrirlo a la red.

<p><img src="docs/img/titulos/s-desde-el-celular.png" alt="Desde el celular" height="26"/></p>

`iniciar` deja la página abierta para la misma WiFi: la ventana del programa muestra la dirección (algo
como `http://192.168.1.19:8323`) y la clave de **base**. No queda abierta a internet.

<p><img src="docs/img/titulos/s-opciones.png" alt="Opciones" height="26"/></p>

| Opción | Qué hace |
|---|---|
| `--port COM3` | El puerto USB del nodo. **Sin `--port` ni `--ble` se conecta sola, como el celular:** al nodo enchufado por USB o, si no hay, a uno emparejado por Bluetooth (primero el de la última vez). |
| `--ble NOMBRE` | El nodo **por Bluetooth** en vez de USB (su nombre o dirección; tiene que estar emparejado). Mientras la PC lo tiene, el celular no se le puede conectar por Bluetooth. **Experimental:** en Windows la conexión con nodos ESP32 se abre y se cierra sin terminar (mejor USB); en Mac anda, y si se traba, olvidá el nodo en Bluetooth y emparejalo de nuevo. |
| `--lan` | Abre la página para los aparatos de la misma red (es lo que hace `iniciar`). |
| `--http 8323` | El puerto de la página. |
| `--db data/base.db` | Dónde guarda el historial. |
| `--demo` | Sin nodo: un grupo inventado (el de las capturas) para probar la página. Arranca de cero cada vez. |

* * *

<a id="como-funciona"></a>
<p><img src="docs/img/titulos/como-funciona.png" alt="Cómo funciona" width="100%"/></p>

```
 nodo ──USB o Bluetooth──► Calandria Base (en la PC) ──► página web (PC, celular)
                               │
                               ├─ data/base.db: mensajes, posiciones, mediciones, waypoints
                               ├─ data/dem y data/landcover: relieve, monte y ciudad (se bajan una vez)
                               ├─ el bot: le pregunta a Ollama (en esa PC o en otra)
                               └─ Vlad y el panel del MK3: solo programas de esta misma PC
```

Para quien programa el otro lado (Vlad), todo solo desde `127.0.0.1` y con `Authorization: Bearer <token>`:

| Qué | Cómo |
|---|---|
| Panel del MK3 | `POST /api/panel` con `{"msg": "MK3/1;t=ojos;cara=pensando"}` (máx. 233 bytes); `GET /api/panel/eventos` (SSE: cada mensaje del MK3 tal cual, más `event: conexion`); `GET /api/panel/estado`. Token en `data/panel.json`, que la base crea sola. Formato: el contrato del MK3 en su firmware. |
| Vlad como bot | La base le hace `POST` a su dirección con `{"texto", "remitente", "nodo": "!xxxxxxxx", "lugar": "dm" o "grupo"}` y espera `{"texto": "respuesta"}` (hasta 2 min). |

Mientras alguien escucha los eventos, la base le manda un "sigo acá" al MK3 cada 30 s; si no escucha nadie,
no, y el MK3 se duerme solo a los 3 minutos.

Python con la librería oficial [meshtastic](https://github.com/meshtastic/python), FastAPI y una página sin
frameworks (Leaflet para el mapa). Las cuentas de alcance, perfil y cobertura son las de CalandriApp,
pasadas a Python con numpy.

<a id="privacidad"></a>
<p><img src="docs/img/titulos/privacidad.png" alt="Privacidad" width="100%"/></p>

- **Todo queda en la PC de la base.** Sin cuentas en ningún servicio, sin nube. Lo único que sale a
  internet es la descarga de mapas, relieve y monte y ciudad (sin datos tuyos).
- La clave del grupo nunca llega a la página salvo para quien administra (el QR).
- "Sin usuario" deja leer el chat del grupo y ver las posiciones a quien llegue a la página: por eso no
  queda abierta a internet.
- El bot no ve el mapa ni los mensajes de nadie más que la conversación en la que contesta.
- Los tokens de Vlad y del panel quedan en `data/` (nunca en el repo) y no llegan a la página. El panel solo
  se maneja desde la PC de la base, aunque la página esté abierta a la red de tu casa.

<a id="lo-que-viene"></a>
<p><img src="docs/img/titulos/lo-que-viene.png" alt="Lo que viene" width="100%"/></p>

- Configurar y reiniciar a distancia los otros nodos del grupo (con administración remota de Meshtastic).

<a id="la-familia-calandria"></a>
<p><img src="docs/img/titulos/la-familia-calandria.png" alt="La familia Calandria" width="100%"/></p>

| Proyecto | Qué es | Última versión |
|---|---|---|
| [**CalandriApp**](https://github.com/proto-hommer/calandriapp) | La app Android. Anda con **cualquier** nodo Meshtastic con Bluetooth. | [![app](https://img.shields.io/github/v/release/proto-hommer/calandriapp?label=&color=2ea44f)](https://github.com/proto-hommer/calandriapp/releases/latest) |
| [**Calandria MK1 epaper**](https://github.com/proto-hommer/calandria-mk1-epaper) | Un nodo de bolsillo con pantalla e-paper, hecho a mano, y su firmware. | [![mk1](https://img.shields.io/github/v/release/proto-hommer/calandria-mk1-epaper?label=&color=ff7a2f)](https://github.com/proto-hommer/calandria-mk1-epaper/releases/latest) |
| **Calandria Base** (este repo) | El cliente web para un nodo fijo conectado a una PC, con bot de IA. | 0.2.4 alpha |
| [**Calandria Flasher**](https://github.com/proto-hommer/calandria-flasher) | Una página web para instalarle el firmware al MK1 por USB. | [abrir](https://proto-hommer.github.io/calandria-flasher/) |
| [**calandria-datos**](https://github.com/proto-hommer/calandria-datos) | Los datos de monte y ciudad para calcular el alcance. | — |

<a id="creditos"></a>
<p><img src="docs/img/titulos/creditos-marcas-y-licencias.png" alt="Créditos, marcas y licencias" width="100%"/></p>

- Relieve: SRTM, cortesía del U.S. Geological Survey (Terrain Tiles, AWS Open Data).
- Monte y ciudad: © ESA WorldCover 2021 y altura de copas ETH (Lang et al. 2023), CC BY 4.0, datos
  Copernicus Sentinel modificados.
- Mapas: © colaboradores de OpenStreetMap. Leaflet (BSD-2). QR: qrcodejs (MIT). Letra: Barlow (SIL OFL).
- Meshtastic® es una marca registrada de Meshtastic LLC. Este proyecto no está afiliado ni respaldado por
  Meshtastic LLC.

<a id="licencia"></a>
<p><img src="docs/img/titulos/licencia.png" alt="Licencia" width="100%"/></p>

GPL-3.0, igual que la librería [meshtastic](https://github.com/meshtastic/python) que usa. Ver [LICENSE](LICENSE).
