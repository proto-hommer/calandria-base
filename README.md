# Calandria Base

Cliente web para el **nodo base** de una red [Meshtastic](https://meshtastic.org): un programa que corre en
la PC, queda conectado al nodo por USB y te da una página con el **chat** (grupo, público y privados) y la
**lista de nodos**, con todo guardado en un historial local. Es parte de la familia Calandria, junto con
[CalandriApp](https://github.com/proto-hommer/calandriapp) y el
[Calandria MK1](https://github.com/proto-hommer/calandria-mk1-epaper).

> **Estado:** alpha. Chat, nodos, mapa con recorridos y un bot de IA local
> (con [Ollama](https://ollama.com)) que contesta en la red.

## Cómo funciona

```
 nodo base ──USB──► servidor en la PC ──► página web (chat, nodos, mapa, bot)
                        │                    se abre en el navegador
                        ├─ guarda todo en data/base.db (mensajes, posiciones, nodos)
                        └─ bot: le pregunta a Ollama, en esta misma PC
```

- **Todo queda en tu PC.** No hay cuentas, ni nube, ni nada que salga a internet.
- La página escucha **solo en esta PC** (`127.0.0.1`). Abrirla desde el celular en la red de casa es una
  etapa que viene, con contraseña.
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

o con doble clic en `iniciar.bat`. Después abrí **http://localhost:8323**.

| Opción | Qué hace |
|---|---|
| `--port COM3` | El puerto del nodo. Si no lo ponés, lo busca solo. |
| `--http 8323` | El puerto de la página. |
| `--db data/base.db` | Dónde guarda el historial. |

Mientras el programa tiene el USB, la app oficial o CalandriApp deberían poder seguir conectándose al mismo
nodo por Bluetooth (falta confirmarlo con más nodos).

## En la página

- **Chats:** el canal del grupo, el público y los privados. Doble clic en un mensaje para responderlo;
  clic en el nombre de alguien para escribirle en privado. Cada mensaje tuyo muestra si llegó:
  `·` enviado, `✓` otro nodo lo repitió, `✓✓` entregado (en privados), `!` no llegó.
- **Nodos:** todos los que oyó la base, del más reciente al más viejo, con saltos, señal y batería.
  Los que no se oyen hace más de 2 horas aparecen apagados.
- El contador de bytes avisa cuando el mensaje no entra en un paquete (200 bytes; los acentos cuentan doble).

- **Mapa:** los nodos con posición (los que no se oyen hace más de 2 horas, solo si los pedís). Clic en uno
  para escribirle o ver su recorrido de las últimas 24 horas. Los mapas son de OpenStreetMap.
- **Bot:** se prende y se apaga desde la página. Para cada lugar (privados, grupo, público) elegís si
  contesta **siempre**, **si lo nombran** o **nunca**. "Si lo nombran" es cuando el mensaje dice `bot`,
  `ia:` o el nombre de la base, o cuando le responden a un mensaje del bot.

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

## Licencia

GPL-3.0. Usa la librería [meshtastic](https://github.com/meshtastic/python) (GPL-3.0).
