# Calandria Base

Cliente web para el **nodo base** de una red [Meshtastic](https://meshtastic.org): un programa que corre en
la PC, queda conectado al nodo por USB y te da una página con el **chat** (grupo, público y privados) y la
**lista de nodos**, con todo guardado en un historial local. Es parte de la familia Calandria, junto con
[CalandriApp](https://github.com/proto-hommer/calandriapp) y el
[Calandria MK1](https://github.com/proto-hommer/calandria-mk1-epaper).

> **Estado:** alpha. Chat, nodos, mapa con recorridos y un bot de IA local
> (con [Ollama](https://ollama.com)) que contesta en la red.

Se ve y se lee igual que CalandriApp: los mismos colores (cian = la base, naranja = lo que pide atención,
violeta = ajenos que repiten), las mismas formas de nodo, las barras de señal y el mapa oscuro.

## Cómo funciona

```
 nodo base ──USB──► servidor en la PC ──► página web (chat, nodos, mapa, bot)
                        │                    se abre en el navegador
                        ├─ guarda todo en data/base.db (mensajes, posiciones, nodos)
                        └─ bot: le pregunta a Ollama, en esta misma PC
```

- **Todo queda en tu PC.** No hay cuentas, ni nube, ni nada que salga a internet.
- La página escucha **solo en esta PC**, salvo que la arranques con `--lan` (ver abajo): ahí la abren los
  aparatos de tu WiFi, con clave.
- Las claves de los canales nunca llegan a la página.
- Funciona con **cualquier** nodo Meshtastic por USB, no solo con los Calandria.

## Instalar y usar (Windows)

Hace falta [Python](https://www.python.org/downloads/) 3.11 o más nuevo.

```
git clone https://github.com/proto-hommer/calandria-base
cd calandria-base
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
```

Enchufá el nodo por USB y arrancalo:

```
.venv\Scripts\python -m base
```

o con doble clic en `iniciar.bat`, que además la deja abierta para el celular. Después abrí
**http://localhost:8323**. Al arrancar se ve una intro corta, la misma de CalandriApp (un toque la saltea).

### En una Mac

1. Instalá **Python 3** desde https://www.python.org/downloads/ (el instalador oficial).
2. Bajá este repo (botón verde **Code → Download ZIP**) y descomprimilo donde quieras.
3. Si el nodo va por **Bluetooth**: emparejalo antes desde **Ajustes del Sistema → Bluetooth** (PIN 123456 o
   el de su pantalla) y escribí su nombre (el que muestra la Mac, ej. `MC2B_1a2b`) en un archivo de texto
   `nodo-bluetooth.txt` dentro de la carpeta. Si va por **USB**, no hace falta nada.
4. Doble clic en **`iniciar.command`**. La primera vez arma todo y tarda unos minutos.
   - Si la Mac dice que "no se puede abrir porque es de un desarrollador no identificado": clic derecho →
     **Abrir** → **Abrir**. Es una sola vez.
   - Va a pedir permiso de **Bluetooth** para la Terminal (aceptá) y, para que entren otros aparatos,
     permiso de **conexiones entrantes** (aceptá).

El bot de esa base puede usar el modelo de otra PC: en **Bot → Ollama** se pone su dirección (por ejemplo,
la de la PC de casa en Tailscale, `http://100.x.y.z:11434`). En esa PC, Ollama tiene que aceptar conexiones
de afuera (variable `OLLAMA_HOST=0.0.0.0`). También se puede instalar Ollama en la misma Mac: en una con
chip Apple (M1 o más nueva) y 16 GB, `qwen3:8b` anda bien.

### Desde el celular, en la WiFi de casa

Con `--lan` (lo que hace `iniciar.bat`) la página también se abre desde el celular u otra PC conectados a
la misma WiFi. La ventana del programa muestra la dirección (algo como `http://192.168.1.19:8323`) y la
**clave**, que también queda en `data/clave.txt`. La primera vez Windows pregunta si deja pasar a Python
por la red: aceptá solo **redes privadas**. Desde la misma PC no pide clave.

No queda abierta a internet: para usarla desde afuera de casa hace falta algo más (ver *Lo que viene*).

| Opción | Qué hace |
|---|---|
| `--port COM3` | El puerto del nodo. Si no lo ponés, lo busca solo. |
| `--ble MC1B_dac0` | Conectarse al nodo **por Bluetooth** en vez de USB (su nombre o dirección). El nodo tiene que estar emparejado con la PC (Configuración → Bluetooth, PIN 123456 o el de su pantalla). Mientras la PC lo tiene, el celular no se le puede conectar por Bluetooth. |
| `--http 8323` | El puerto de la página. |
| `--db data/base.db` | Dónde guarda el historial. |
| `--lan` | La abre también para el celular u otros aparatos de la WiFi de casa, con clave. |

Mientras el programa tiene el USB, la app oficial o CalandriApp deberían poder seguir conectándose al mismo
nodo por Bluetooth (falta confirmarlo con más nodos).

## En la página

- **Chats:** el canal del grupo, el público y los privados. Doble clic en un mensaje para responderlo;
  clic en el nombre de alguien para escribirle en privado. Cada mensaje tuyo muestra si llegó:
  `·` enviado, `✓` otro nodo lo repitió, `✓✓` entregado (en privados), `!` no llegó.
- **Nodos:** primero el grupo (los favoritos de la base, que es como CalandriApp marca a los del grupo, y
  los que se oyen en el canal privado), después repetidores y otros. Con saltos, señal y batería; los del
  grupo que no se oyen hace más de una hora (13 h los fijos) aparecen perdidos, con el anillo naranja.
- El contador de bytes avisa cuando el mensaje no entra en un paquete (200 bytes; los acentos cuentan doble).

- **Mapa:** los del grupo siempre; los ajenos, si se oyeron en la última media hora. Las herramientas son
  las de la app: **TODO** (ver todos), **RAS** (rastros de 24 h), **MED** (lo medido de verdad: cada
  paquete que llegó directo, pintado donde estaba el otro, de "al límite" a "fuerte") y **REP** (mostrar u
  ocultar los ajenos). También se ven los waypoints que manda el grupo.
- **Ficha del nodo:** tocando un nodo en el mapa o en la lista. Igual que en la app: oído, enlace con
  barras y distancia desde la base; **Mensaje**, **Medir señal** (como el MK1: la ida y la vuelta con el
  SNR de cada salto, el enlace y el salto más débil) y **Más** (batería, SNR, rastro, ★ favorito,
  pedir datos, olvidar). **Ocultar 1 min** lo saca del mapa un minuto, para que no tape lo que querés
  mostrar.
- **Antena, alcance y perfil** (en "Más" de la ficha, como en la app): se carga la antena de cada nodo
  (ganancia, altura, cable, potencia); **Ver alcance** pinta la cobertura con el relieve, el monte y la
  ciudad (25 km alrededor), y **Perfil** muestra el corte del terreno entre la base y el nodo, con la línea
  de vista, la zona de Fresnel, el margen y si el enlace pasa. Usa el relieve del SRTM y los datos de
  [calandria-datos](https://github.com/proto-hommer/calandria-datos); se bajan solos y quedan en `data/`.
- **Waypoints:** clic derecho en el mapa (o mantener apretado en el celular) para crear uno; lo ve todo
  el grupo. Tocándolo se puede borrar.
- **Mensajes rápidos:** los del nodo, arriba del cuadro de texto; se editan desde ahí.
- **Grupo:** el QR y el link para sumar gente, los canales y la radio; unirse con un link, crear un grupo
  nuevo o cambiarle el nombre (igual que la pestaña Grupo de la app). Y la base: su nombre, su rol, los
  saltos, la potencia, cada cuánto manda su posición y su ficha, y **reiniciarla**. Clic en uno
  para escribirle o ver su recorrido de las últimas 24 horas. Los mapas son de OpenStreetMap.
- **Preguntale al bot:** abajo a la izquierda, un chat chico para dudas (LoRa, antenas, la app). No sale
  por la radio: lo contesta el modelo de la PC. La charla queda solo en ese navegador.
- **Bot:** se prende y se apaga desde la página. Para cada lugar (privados, grupo, público) elegís si
  contesta **siempre**, **si lo nombran** o **nunca**. "Si lo nombran" es cuando el mensaje dice `bot`,
  `ia:` o el nombre de la base, o cuando le responden a un mensaje del bot.

## Entrar

Desde la misma PC se entra directo, como administrador. Desde otro aparato, después de la intro aparece
**Entrar**:

- **Sin usuario** ("Entrar sin usuario"): el cliente común. Mensajes, mapa, nodos y grupo; sin el bot de
  IA y sin cambiar nada de la configuración (ni el QR del grupo, que lleva su clave).
- **Cliente + bot**: lo mismo, más el bot de IA.
- **Administra la base**: como estar en la PC de la base. El usuario **base** entra con la clave de
  `data/clave.txt`; los demás se agregan en **Bot → Usuarios**.

Las contraseñas se guardan cifradas (PBKDF2) en `data/usuarios.json`. Ojo: "sin usuario" deja leer el
chat del grupo y ver las posiciones a cualquiera que llegue a la página, así que conviene que la página
no quede abierta a internet (alcanza con la WiFi de casa o una red privada como Tailscale).

## El bot

Necesita [Ollama](https://ollama.com) con un modelo bajado. Por defecto usa `qwen3:8b` (unos 5 GB; con una
placa de video de 8 GB o más contesta en menos de un segundo):

```
ollama pull qwen3:8b
```

Cada respuesta ocupa la radio de toda la zona, así que el bot tiene topes:

- contesta corto: una o dos oraciones, menos de 200 bytes, sin listas ni emojis;
- una respuesta por persona cada 20 segundos, 6 por minuto en total y 1 por minuto en el canal público;
- nunca le contesta a un nodo con "bot" en el nombre, para que dos bots no se respondan para siempre;
- ignora lo que llega en los primeros 30 segundos de conexión (el nodo pasa mensajes viejos que tenía
  guardados).

Mientras está prendido, deja el modelo cargado en la placa de video para no tardar un minuto en el
primer mensaje. La configuración queda en `data/bot.json`.

## Lo que viene

- Varias bases en la misma página (por ejemplo, una en casa y otra en el trabajo).

## Datos

- Relieve: SRTM, cortesía del U.S. Geological Survey (Terrain Tiles, AWS Open Data).
- Monte y ciudad: © ESA WorldCover 2021 y altura de copas ETH (Lang et al. 2023), CC BY 4.0, datos
  Copernicus Sentinel modificados.
- Mapas: © colaboradores de OpenStreetMap.

## Licencia

GPL-3.0. Usa la librería [meshtastic](https://github.com/meshtastic/python) (GPL-3.0).
