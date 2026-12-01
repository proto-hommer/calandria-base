"""Lo que guarda la base en disco: mensajes, posiciones y la última foto de cada nodo (SQLite)."""
import json
import sqlite3
import threading
import time
from pathlib import Path

BROADCAST = 0xFFFFFFFF

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id       INTEGER PRIMARY KEY AUTOINCREMENT,
    pkt_id   INTEGER,
    ts       REAL NOT NULL,
    from_num INTEGER NOT NULL,
    to_num   INTEGER NOT NULL,
    channel  INTEGER NOT NULL DEFAULT 0,
    conv     TEXT NOT NULL,
    text     TEXT NOT NULL,
    dir      TEXT NOT NULL,          -- 'in' | 'out'
    snr      REAL,
    rssi     INTEGER,
    hops     INTEGER,
    reply_id INTEGER,
    status   TEXT,                   -- salientes: enviando | enviado | repetido | entregado | error:<motivo>
    origin   TEXT                    -- salientes: 'web' | 'bot'
);
CREATE UNIQUE INDEX IF NOT EXISTS messages_pkt ON messages(from_num, pkt_id) WHERE pkt_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS messages_conv ON messages(conv, id);

CREATE TABLE IF NOT EXISTS positions (
    node INTEGER NOT NULL,
    ts   REAL NOT NULL,
    lat  REAL NOT NULL,
    lon  REAL NOT NULL,
    alt  INTEGER,
    PRIMARY KEY (node, ts)
);

CREATE TABLE IF NOT EXISTS measurements (
    ts    REAL NOT NULL,             -- un paquete que llegó DIRECTO, con la posición de quien lo mandó
    node  INTEGER NOT NULL,
    lat   REAL NOT NULL,
    lon   REAL NOT NULL,
    dist  REAL NOT NULL,             -- metros hasta la base
    rssi  INTEGER NOT NULL,
    snr   REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS measurements_node ON measurements(node, ts);

CREATE TABLE IF NOT EXISTS waypoints (
    id      INTEGER PRIMARY KEY,     -- el id del waypoint en Meshtastic
    node    INTEGER NOT NULL,        -- quién lo mandó
    ts      REAL NOT NULL,
    data    TEXT NOT NULL            -- name, description, lat, lon, icon, expire
);

CREATE TABLE IF NOT EXISTS antennas (
    num   INTEGER PRIMARY KEY,       -- la antena de cada nodo, cargada a mano (como en la app)
    data  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS antennas_shared (
    num   INTEGER PRIMARY KEY,       -- la que mandó su dueño por el canal del grupo (CALANDRIA/1;ant=…)
    data  TEXT NOT NULL,
    ts    REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS group_members (
    num   INTEGER NOT NULL,          -- oído por el canal privado de ese grupo
    fp    TEXT NOT NULL,             -- huella del grupo (nombre + clave), ver group.fingerprint
    since REAL NOT NULL,
    PRIMARY KEY (num, fp)
);

CREATE TABLE IF NOT EXISTS members (
    num   INTEGER PRIMARY KEY,       -- nodos oídos en el canal privado del grupo (índice 0)
    since REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS nodes (
    num     INTEGER PRIMARY KEY,
    data    TEXT NOT NULL,
    updated REAL NOT NULL
);
"""


def conv_of(from_num: int, to_num: int, channel: int, me: int) -> str:
    """Conversación de un mensaje: 'ch:<índice>' si fue a todos, 'dm:<nodo>' si fue privado."""
    if to_num == BROADCAST:
        return f"ch:{channel}"
    return f"dm:{to_num if from_num == me else from_num}"


class Store:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    # --- mensajes ---

    def add_message(self, **m) -> dict | None:
        """Guarda un mensaje; None si ya estaba (el mismo paquete oído dos veces)."""
        m.setdefault("ts", time.time())
        cols = ",".join(m)
        with self.lock:
            cur = self.db.execute(
                f"INSERT OR IGNORE INTO messages ({cols}) VALUES ({','.join('?' * len(m))})", tuple(m.values())
            )
            self.db.commit()
            if cur.rowcount == 0:
                return None
            row = self.db.execute("SELECT * FROM messages WHERE id = ?", (cur.lastrowid,)).fetchone()
        return dict(row)

    def set_status(self, pkt_id: int, status: str, me: int) -> dict | None:
        """Actualiza el estado de un mensaje nuestro. No baja de 'entregado' a 'repetido'."""
        with self.lock:
            row = self.db.execute(
                "SELECT * FROM messages WHERE pkt_id = ? AND from_num = ? AND dir = 'out'", (pkt_id, me)
            ).fetchone()
            if row is None or row["status"] == "entregado" or row["status"] == status:
                return None
            self.db.execute("UPDATE messages SET status = ? WHERE id = ?", (status, row["id"]))
            self.db.commit()
            row = self.db.execute("SELECT * FROM messages WHERE id = ?", (row["id"],)).fetchone()
        return dict(row)

    def messages(self, conv: str, before: int | None = None, limit: int = 100) -> list[dict]:
        q, args = "SELECT * FROM messages WHERE conv = ?", [conv]
        if before:
            q += " AND id < ?"
            args.append(before)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self.lock:
            rows = self.db.execute(q, args).fetchall()
        return [dict(r) for r in reversed(rows)]

    def conversations(self) -> list[dict]:
        """Cada conversación con su último mensaje."""
        with self.lock:
            rows = self.db.execute(
                "SELECT m.* FROM messages m JOIN (SELECT conv, MAX(id) AS id FROM messages GROUP BY conv) l "
                "ON m.id = l.id ORDER BY m.id DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def recent(self, conv: str, limit: int) -> list[dict]:
        return self.messages(conv, limit=limit)

    # --- posiciones y nodos ---

    def add_position(self, node: int, lat: float, lon: float, alt: int | None, ts: float | None = None) -> bool:
        ts = ts or time.time()
        with self.lock:
            last = self.db.execute(
                "SELECT lat, lon FROM positions WHERE node = ? ORDER BY ts DESC LIMIT 1", (node,)
            ).fetchone()
            if last and abs(last["lat"] - lat) < 1e-6 and abs(last["lon"] - lon) < 1e-6:
                return False  # misma posición: no llenar el recorrido de puntos repetidos
            self.db.execute("INSERT OR IGNORE INTO positions VALUES (?,?,?,?,?)", (node, ts, lat, lon, alt))
            self.db.commit()
        return True

    def track(self, node: int, since: float) -> list[dict]:
        with self.lock:
            rows = self.db.execute(
                "SELECT ts, lat, lon, alt FROM positions WHERE node = ? AND ts >= ? ORDER BY ts", (node, since)
            ).fetchall()
        return [dict(r) for r in rows]

    def add_measurement(self, node: int, lat: float, lon: float, dist: float, rssi: int, snr: float) -> dict | None:
        """Una por nodo cada 20 s y por lugar (~100 m): mil paquetes desde el mismo lugar son una medición."""
        now = time.time()
        with self.lock:
            last = self.db.execute(
                "SELECT ts, lat, lon FROM measurements WHERE node = ? ORDER BY ts DESC LIMIT 1", (node,)
            ).fetchone()
            if last and (now - last["ts"] < 20 or (abs(last["lat"] - lat) < 0.0009 and abs(last["lon"] - lon) < 0.0011
                                                    and now - last["ts"] < 600)):
                return None
            self.db.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?,?)", (now, node, lat, lon, dist, rssi, snr))
            self.db.commit()
        return {"ts": now, "node": node, "lat": lat, "lon": lon, "dist": dist, "rssi": rssi, "snr": snr}

    def measurements(self, since: float) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT * FROM measurements WHERE ts >= ? ORDER BY ts", (since,)).fetchall()
        return [dict(r) for r in rows]

    def tracks(self, since: float) -> dict[int, list]:
        with self.lock:
            rows = self.db.execute("SELECT node, lat, lon FROM positions WHERE ts >= ? ORDER BY ts", (since,)).fetchall()
        out: dict[int, list] = {}
        for r in rows:
            out.setdefault(r["node"], []).append([r["lat"], r["lon"]])
        return out

    def save_waypoint(self, wid: int, node: int, data: dict):
        with self.lock:
            self.db.execute(
                "INSERT INTO waypoints VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET node = excluded.node, "
                "ts = excluded.ts, data = excluded.data", (wid, node, time.time(), json.dumps(data)))
            self.db.commit()

    def delete_waypoint(self, wid: int):
        with self.lock:
            self.db.execute("DELETE FROM waypoints WHERE id = ?", (wid,))
            self.db.commit()

    def waypoints(self) -> list[dict]:
        now = time.time()
        with self.lock:
            rows = self.db.execute("SELECT * FROM waypoints").fetchall()
        out = []
        for r in rows:
            d = json.loads(r["data"])
            if d.get("expire") and d["expire"] < now:
                continue
            out.append({"id": r["id"], "node": r["node"], "ts": r["ts"], **d})
        return out

    def antennas(self) -> dict[int, dict]:
        with self.lock:
            return {r["num"]: json.loads(r["data"]) for r in self.db.execute("SELECT * FROM antennas").fetchall()}

    def set_antenna(self, num: int, data: dict | None):
        with self.lock:
            if data is None:
                self.db.execute("DELETE FROM antennas WHERE num = ?", (num,))
            else:
                self.db.execute("INSERT INTO antennas VALUES (?, ?) ON CONFLICT(num) DO UPDATE SET data = excluded.data",
                                (num, json.dumps(data)))
            self.db.commit()

    def shared_antennas(self) -> dict[int, dict]:
        with self.lock:
            return {r["num"]: json.loads(r["data"]) for r in self.db.execute("SELECT * FROM antennas_shared").fetchall()}

    def set_shared_antenna(self, num: int, data: dict) -> bool:
        """True si cambió."""
        with self.lock:
            old = self.db.execute("SELECT data FROM antennas_shared WHERE num = ?", (num,)).fetchone()
            if old and json.loads(old["data"]) == data:
                return False
            self.db.execute("INSERT INTO antennas_shared VALUES (?, ?, ?) ON CONFLICT(num) DO UPDATE SET "
                            "data = excluded.data, ts = excluded.ts", (num, json.dumps(data), time.time()))
            self.db.commit()
            return True

    def add_member(self, num: int) -> bool:
        with self.lock:
            cur = self.db.execute("INSERT OR IGNORE INTO members VALUES (?, ?)", (num, time.time()))
            self.db.commit()
        return cur.rowcount > 0

    def add_group_member(self, num: int, fp: str) -> bool:
        with self.lock:
            cur = self.db.execute("INSERT OR IGNORE INTO group_members VALUES (?, ?, ?)", (num, fp, time.time()))
            self.db.commit()
        return cur.rowcount > 0

    def group_members(self) -> dict[str, set[int]]:
        with self.lock:
            rows = self.db.execute("SELECT num, fp FROM group_members").fetchall()
        out: dict[str, set[int]] = {}
        for r in rows:
            out.setdefault(r["fp"], set()).add(r["num"])
        return out

    def swap_channels(self, a: int, b: int):
        """Los mensajes de cada canal siguen a su grupo cuando cambian de lugar."""
        with self.lock:
            self.db.execute("UPDATE messages SET conv = 'tmp-swap', channel = ? WHERE conv = ?", (b, f"ch:{a}"))
            self.db.execute("UPDATE messages SET conv = ?, channel = ? WHERE conv = ?", (f"ch:{a}", a, f"ch:{b}"))
            self.db.execute("UPDATE messages SET conv = ? WHERE conv = 'tmp-swap'", (f"ch:{b}",))
            self.db.commit()

    def members(self) -> set[int]:
        with self.lock:
            return {r["num"] for r in self.db.execute("SELECT num FROM members").fetchall()}

    def save_node(self, node: dict):
        with self.lock:
            self.db.execute(
                "INSERT INTO nodes VALUES (?,?,?) ON CONFLICT(num) DO UPDATE SET data = excluded.data, "
                "updated = excluded.updated",
                (node["num"], json.dumps(node), time.time()),
            )
            self.db.commit()

    def saved_nodes(self) -> list[dict]:
        with self.lock:
            rows = self.db.execute("SELECT data FROM nodes").fetchall()
        return [json.loads(r["data"]) for r in rows]
