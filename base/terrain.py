"""Relieve, monte y ciudad, alcance, perfil y cobertura: lo mismo que CalandriApp (mesh/Range.kt, Profile.kt,
Coverage.kt y map/Dem.kt, LandCover.kt), en Python. Los números y fórmulas son los de la app.

Relieve: "Terrain Tiles" de AWS Open Data (SRTM, formato terrarium), zoom 12 (~32 m por píxel en Córdoba).
Monte y ciudad: los tiles de calandria-datos (ESA WorldCover 2021 + altura de copas ETH), misma grilla.
Los tiles se guardan en data/dem y data/landcover y sirven sin internet.
"""
import io
import logging
import math
import threading
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from PIL import Image

log = logging.getLogger("base.terrain")

ZOOM = 12
SIZE = 256
WORLD_PX = SIZE * (1 << ZOOM)
EARTH_R = 6_371_000.0
K = 4.0 / 3.0
DEM_URL = "https://elevation-tiles-prod.s3.amazonaws.com/terrarium/{z}/{x}/{y}.png"
COVER_URL = "https://proto-hommer.github.io/calandria-datos/landcover/12/{x}/{y}.png"
UA = "CalandriaBase/1.0"  # genérico, sin datos del usuario
DEM_ATTRIBUTION = "Relieve: SRTM, cortesía del U.S. Geological Survey (Terrain Tiles, AWS Open Data)"
COVER_ATTRIBUTION = ("Monte y ciudad: © ESA WorldCover 2021 y altura de copas ETH (Lang et al. 2023), CC BY 4.0, "
                     "datos Copernicus Sentinel modificados")

# --- Range.kt ---
RX_HEIGHT_M = 1.5
RX_GAIN_DBI = 2.0
FADE_MARGIN_DB = 10.0
URBAN_CLUTTER_DB = 20.0
NOISE_FIGURE_DB = 6.0
FREQ_MHZ = 915.0
COVER_RADIUS_M = 25_000.0
FULL_SCALE_DB = 40.0
MID_PATH_FACTOR = 0.5
STREET_WIDTH_M = 27.0

SF = {"SHORT_TURBO": 7, "SHORT_FAST": 7, "SHORT_SLOW": 8, "MEDIUM_FAST": 9, "MEDIUM_TURBO": 9, "MEDIUM_SLOW": 10,
      "LONG_FAST": 11, "LONG_TURBO": 11, "LONG_MODERATE": 11, "LONG_SLOW": 12}
BW_KHZ = {"SHORT_TURBO": 500, "SHORT_FAST": 250, "SHORT_SLOW": 250, "MEDIUM_FAST": 250, "MEDIUM_TURBO": 500,
          "MEDIUM_SLOW": 250, "LONG_FAST": 250, "LONG_TURBO": 500, "LONG_MODERATE": 125, "LONG_SLOW": 125}


@dataclass
class Antenna:
    """Antena de un nodo, cargada a mano (Meshtastic no transmite ganancia ni altura). txDbm: el SX1262 llega a 22."""
    gainDbi: float = RX_GAIN_DBI
    heightM: float = RX_HEIGHT_M
    cableDb: float = 0.0
    txDbm: int = 22
    gpsHeight: bool = False

    @staticmethod
    def from_dict(d: dict | None) -> "Antenna | None":
        if not d:
            return None
        return Antenna(float(d.get("gainDbi", 2)), float(d.get("heightM", 1.5)), float(d.get("cableDb", 0)),
                       int(d.get("txDbm", 22)), bool(d.get("gpsHeight", False)))


HANDHELD = Antenna()


def sensitivity_dbm(preset: str) -> float | None:
    sf, bw = SF.get(preset), BW_KHZ.get(preset)
    if not sf or not bw:
        return None
    return -174 + 10 * math.log10(bw * 1000) + NOISE_FIGURE_DB - 2.5 * (sf - 4)


def estimate(a: Antenna, preset: str) -> dict | None:
    """Alcance grueso hacia uno de mano: tierra plana (dos rayos), tope de horizonte y espacio libre. Sin relieve."""
    sens = sensitivity_dbm(preset)
    if sens is None:
        return None
    ht = max(a.heightM, 0.5)
    max_loss = a.txDbm + a.gainDbi - a.cableDb + RX_GAIN_DBI - sens - FADE_MARGIN_DB
    horizon = 4120.0 * (math.sqrt(ht) + math.sqrt(RX_HEIGHT_M))

    def reach(loss):
        plane = 10 ** ((loss + 20 * math.log10(ht) + 20 * math.log10(RX_HEIGHT_M)) / 40)
        free = 10 ** ((loss - 20 * math.log10(FREQ_MHZ) + 27.55) / 20)
        return min(plane, free, horizon)

    return {"openM": reach(max_loss), "urbanM": reach(max_loss - URBAN_CLUTTER_DB), "horizonM": horizon,
            "maxLossDb": max_loss}


# --- Web Mercator ---
def tile_xf(lon):
    return (lon + 180.0) / 360.0 * (1 << ZOOM)


def tile_yf(lat):
    r = math.radians(max(-85.0, min(85.0, lat)))
    return (1.0 - math.log(math.tan(r) + 1.0 / math.cos(r)) / math.pi) / 2.0 * (1 << ZOOM)


def lat_lon_of_px(x, y):
    return math.degrees(math.atan(math.sinh(math.pi * (1 - 2.0 * y / WORLD_PX)))), x / WORLD_PX * 360.0 - 180.0


def distance_m(a_lat, a_lon, b_lat, b_lon):
    p1, p2 = math.radians(a_lat), math.radians(b_lat)
    dp, dl = p2 - p1, math.radians(b_lon - a_lon)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(h)))


# --- tiles (relieve y cobertura del suelo) ---
class Tiles:
    def __init__(self, root: Path):
        self.root = root
        self.cache: dict = {}
        self.absent: set = set()
        self.lock = threading.Lock()

    def _get(self, kind: str, x: int, y: int, network: bool):
        n = 1 << ZOOM
        if not (0 <= x < n and 0 <= y < n):
            return None
        key = (kind, x, y)
        with self.lock:
            if key in self.cache:
                return self.cache[key]
        f = self.root / kind / str(ZOOM) / str(x) / f"{y}.png"
        if not f.is_file():
            if not network or key in self.absent:
                return None
            url = (DEM_URL if kind == "dem" else COVER_URL).format(z=ZOOM, x=x, y=y)
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=15) as r:
                    data = r.read()
            except urllib.error.HTTPError as e:
                if e.code == 404:  # fuera de la zona publicada: no volver a pedirlo. Un corte de red sí se reintenta.
                    self.absent.add(key)
                return None
            except OSError:
                return None
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_suffix(".tmp")
            tmp.write_bytes(data)
            tmp.replace(f)
        try:
            im = Image.open(f)
            if kind == "dem":
                a = np.asarray(im.convert("RGB"), dtype=np.float64)
                arr = (a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768).astype(np.float32)
            else:
                arr = np.asarray(im.convert("L"), dtype=np.uint8)  # gris: el byte (clase << 4 | copas / 2 m)
        except Exception:
            return None
        if arr.shape != (SIZE, SIZE):
            return None
        with self.lock:
            if len(self.cache) > 200:
                self.cache.clear()
            self.cache[key] = arr
        return arr

    def dem(self, x, y, network=True):
        return self._get("dem", x, y, network)

    def cover(self, x, y, network=True):
        return self._get("landcover", x, y, network)

    def elevation(self, lat, lon, network=True) -> float | None:
        fx, fy = tile_xf(lon) * SIZE, tile_yf(lat) * SIZE
        x0, y0 = math.floor(fx - 0.5), math.floor(fy - 0.5)
        tx, ty = fx - 0.5 - x0, fy - 0.5 - y0
        vals = []
        for dy in (0, 1):
            for dx in (0, 1):
                gx, gy = x0 + dx, y0 + dy
                t = self.dem(gx // SIZE, gy // SIZE, network)
                if t is None:
                    return None
                vals.append(float(t[gy % SIZE, gx % SIZE]))
        return (vals[0] * (1 - tx) + vals[1] * tx) * (1 - ty) + (vals[2] * (1 - tx) + vals[3] * tx) * ty

    def class_at(self, lat, lon, network=True) -> int:
        fx, fy = tile_xf(lon), tile_yf(lat)
        x, y = math.floor(fx), math.floor(fy)
        t = self.cover(x, y, network)
        if t is None:
            return 0
        px = min(SIZE - 1, max(0, int((fx - x) * SIZE)))
        py = min(SIZE - 1, max(0, int((fy - y) * SIZE)))
        return int(t[py, px])


# --- LandCover.kt ---
def class_of(px):
    return (px >> 4) & 0x0F


def canopy_of(px):
    return (px & 0x0F) * 2.0


def clutter_height_m(px: int) -> float:
    canopy, c = canopy_of(px), class_of(px)
    if c == 1:
        return canopy if canopy >= 2 else 6.0   # monte
    if c == 2:
        return canopy if canopy >= 2 else 2.0   # arbustos
    if c == 5:
        return 8.0                              # construido: casas de 1 o 2 plantas
    if c == 10:
        return canopy if canopy >= 2 else 8.0
    if c == 9:
        return canopy if canopy >= 4 else 1.0
    if c == 4:
        return canopy if canopy >= 4 else 0.5
    if c == 0:
        return 0.0
    return canopy if canopy >= 4 else 0.0


def knife_edge_db(v: float) -> float:
    """J(v) de ITU-R P.526 (0 si v ≤ −0,78)."""
    return 0.0 if v <= -0.78 else 6.9 + 20 * math.log10(math.sqrt((v - 0.1) ** 2 + 1) + v - 0.1)


def terminal(px: int, height_m: float, freq_mhz: float) -> tuple[float, float]:
    """Un extremo metido entre obstáculos: (altura para la propagación, pérdida extra), ITU-R P.2108 §3.1."""
    r = clutter_height_m(px)
    if r < 2.0 or height_m >= r:
        return height_m, 0.0
    hdif = r - height_m
    theta = math.degrees(math.atan(hdif / STREET_WIDTH_M))
    nu = 0.342 * math.sqrt(freq_mhz / 1000) * math.sqrt(hdif * theta)
    return r, max(0.0, knife_edge_db(nu) - 6.03)


# --- Profile.kt ---
def sample_points(a, b):
    d = distance_m(a[0], a[1], b[0], b[1])
    n = max(32, min(800, round(d / 30)))
    p1, l1, p2, l2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    delta = d / EARTH_R
    out = []
    for i in range(n + 1):
        f = i / n
        if delta < 1e-9:
            out.append((a[0], a[1]))
            continue
        s = math.sin(delta)
        ka, kb = math.sin((1 - f) * delta) / s, math.sin(f * delta) / s
        x = ka * math.cos(p1) * math.cos(l1) + kb * math.cos(p2) * math.cos(l2)
        y = ka * math.cos(p1) * math.sin(l1) + kb * math.cos(p2) * math.sin(l2)
        z = ka * math.sin(p1) + kb * math.sin(p2)
        out.append((math.degrees(math.atan2(z, math.sqrt(x * x + y * y))), math.degrees(math.atan2(y, x))))
    return out


def profile(tiles: Tiles, a: tuple, a_ant: Antenna, b: tuple, b_ant: Antenna, freq_mhz: float, preset: str) -> dict | None:
    """Perfil entre A y B: terreno con curvatura k=4/3, línea de vista, Fresnel, Deygout de 3 filos, monte y ciudad."""
    pts = sample_points(a, b)
    ground = []
    for la, lo in pts:
        e = tiles.elevation(la, lo)
        if e is None:
            return None
        ground.append(e)
    cls = [tiles.class_at(la, lo) for la, lo in pts]
    has_cover = any(c != 0 for c in cls)
    n = len(ground) - 1
    dist = distance_m(a[0], a[1], b[0], b[1])
    lam = 299.792458 / freq_mhz
    xs = [dist * i / n for i in range(n + 1)]
    terrain = [xs[i] * (dist - xs[i]) / (2 * K * EARTH_R) + ground[i] for i in range(n + 1)]
    ant_a, loss_a = terminal(cls[0], a_ant.heightM, freq_mhz) if has_cover else (a_ant.heightM, 0.0)
    ant_b, loss_b = terminal(cls[-1], b_ant.heightM, freq_mhz) if has_cover else (b_ant.heightM, 0.0)
    obst = [terrain[i] if (i in (0, n) or not has_cover) else terrain[i] + MID_PATH_FACTOR * clutter_height_m(cls[i])
            for i in range(n + 1)]
    h_a, h_b = ground[0] + ant_a, ground[n] + ant_b
    los = [h_a + (h_b - h_a) * xs[i] / max(dist, 1.0) for i in range(n + 1)]
    fres = [math.sqrt(lam * xs[i] * (dist - xs[i]) / max(dist, 1.0)) for i in range(n + 1)]
    worst, worst_ratio = 0, float("inf")
    for i in range(1, n):
        if fres[i] < 0.01:
            continue
        r = (los[i] - obst[i]) / fres[i]
        if r < worst_ratio:
            worst_ratio, worst = r, i
    if worst_ratio == float("inf"):
        worst_ratio = 1.0

    def edges(i0, i1, depth):
        if i1 - i0 < 2 or depth > 1:
            return 0.0
        d = xs[i1] - xs[i0]
        y0 = obst[i0] + (ant_a if i0 == 0 else 0.0)
        y1 = obst[i1] + (ant_b if i1 == n else 0.0)
        best, best_v = -1, -float("inf")
        for i in range(i0 + 1, i1):
            d1, d2 = xs[i] - xs[i0], xs[i1] - xs[i]
            if d1 <= 0 or d2 <= 0:
                continue
            line = y0 + (y1 - y0) * d1 / d
            v = (obst[i] - line) * math.sqrt(2 * d / (lam * d1 * d2))
            if v > best_v:
                best_v, best = v, i
        if best < 0 or best_v <= -0.78:
            return 0.0
        return knife_edge_db(best_v) + edges(i0, best, depth + 1) + edges(best, i1, depth + 1)

    diff = edges(0, n, 0)
    fspl = 20 * math.log10(max(dist, 1.0) / 1000) + 20 * math.log10(freq_mhz) + 32.44
    loss = fspl + diff + loss_a + loss_b
    sens = sensitivity_dbm(preset)
    margin = None
    if sens is not None:
        def budget(tx, rx):
            return tx.txDbm + tx.gainDbi - tx.cableDb + rx.gainDbi - rx.cableDb - sens
        margin = min(budget(a_ant, b_ant), budget(b_ant, a_ant)) - loss
    if margin is None:
        verdict = "PASA" if worst_ratio >= 0.6 else "LIMITE" if worst_ratio >= 0 else "NO_PASA"
    else:
        verdict = "PASA" if margin >= FADE_MARGIN_DB else "LIMITE" if margin >= 0 else "NO_PASA"
    r1 = lambda v: round(v, 1)  # noqa: E731
    return {"distanceM": dist, "xs": [r1(v) for v in xs], "ground": [r1(v) for v in ground],
            "terrain": [r1(v) for v in terrain], "los": [r1(v) for v in los], "fresnel": [r1(v) for v in fres],
            "obstacles": [r1(v) for v in obst] if has_cover else None, "worst": worst, "worstRatio": worst_ratio,
            "diffractionDb": diff, "pathLossDb": loss, "marginDb": margin, "clutterDb": loss_a + loss_b,
            "verdict": verdict, "freqMHz": freq_mhz, "usedCover": has_cover}


# --- Coverage.kt ---
def cmr_rgb(t: np.ndarray) -> np.ndarray:
    """CMRmap (matplotlib) en t ∈ 0..1, como Coverage.cmr."""
    R = np.array([0, .15, .30, .60, 1, .90, .90, .90, 1])
    G = np.array([0, .15, .15, .20, .25, .50, .75, .90, 1])
    B = np.array([0, .50, .75, .50, .15, 0, .10, .50, 1])
    x = np.clip(t, 0, 1) * 8
    i = np.minimum(x.astype(int), 7)
    f = x - i
    return np.stack([(A[i] + (A[i + 1] - A[i]) * f) * 255 for A in (R, G, B)], axis=-1)


def coverage(tiles: Tiles, lat: float, lon: float, ant: Antenna, freq_mhz: float, preset: str,
             progress=lambda done, total: None) -> dict:
    """Señal que le llegaría a uno de mano alrededor del nodo, con el filo que tapa en cada rayo (R2)."""
    sens = sensitivity_dbm(preset)
    if sens is None:
        return {"error": "No se conoce la sensibilidad de este modo de radio."}
    m_per_px = 2 * math.pi * EARTH_R * math.cos(math.radians(lat)) / WORLD_PX
    r = round(COVER_RADIUS_M / m_per_px)
    cx, cy = tile_xf(lon) * SIZE, tile_yf(lat) * SIZE
    x0, y0 = math.floor(cx) - r, math.floor(cy) - r
    n = 2 * r + 1
    tl = [(tx, ty) for tx in range(x0 // SIZE, (x0 + n - 1) // SIZE + 1) for ty in range(y0 // SIZE, (y0 + n - 1) // SIZE + 1)]
    ground = np.full((n, n), np.nan, dtype=np.float32)
    cover = np.zeros((n, n), dtype=np.uint8)
    missing, any_cover = 0, False

    def paste(dst, t, tx, ty):
        gx0, gy0 = tx * SIZE - x0, ty * SIZE - y0
        sx0, sy0 = max(0, -gx0), max(0, -gy0)
        dx0, dy0 = max(0, gx0), max(0, gy0)
        w, h = min(SIZE - sx0, n - dx0), min(SIZE - sy0, n - dy0)
        if w > 0 and h > 0:
            dst[dy0:dy0 + h, dx0:dx0 + w] = t[sy0:sy0 + h, sx0:sx0 + w]

    # Bajar los que falten en paralelo (de a uno, la primera vez en una zona eran 20-30 s); después se leen del disco.
    with ThreadPoolExecutor(max_workers=8) as ex:
        list(ex.map(lambda k: tiles.dem(*k[1:]) if k[0] == "dem" else tiles.cover(*k[1:]),
                    [(kind, tx, ty) for tx, ty in tl for kind in ("dem", "cover")]))
    for i, (tx, ty) in enumerate(tl):
        progress(i, len(tl))
        t = tiles.dem(tx, ty)
        if t is None:
            missing += 1
            continue
        paste(ground, t, tx, ty)
        c = tiles.cover(tx, ty)
        if c is not None:
            any_cover = True
            paste(cover, c, tx, ty)
    progress(len(tl), len(tl))
    if missing:
        return {"error": f"Faltan {missing} de {len(tl)} tiles de relieve y no se pudieron bajar."}

    mid_h = np.array([MID_PATH_FACTOR * clutter_height_m(i) for i in range(256)])
    rx_term = [terminal(i, RX_HEIGHT_M, freq_mhz) for i in range(256)]
    rx_h = np.array([t[0] for t in rx_term])
    rx_loss = np.array([t[1] for t in rx_term])
    c = r
    tx_h, tx_loss = terminal(int(cover[c, c]), ant.heightM, freq_mhz)
    h_tx = float(ground[c, c]) + tx_h
    lam = 299.792458 / freq_mhz
    eirp = ant.txDbm + ant.gainDbi - ant.cableDb + RX_GAIN_DBI - tx_loss
    fspl_const = 20 * math.log10(freq_mhz) + 32.44
    margin = np.full((n, n), -np.inf, dtype=np.float32)
    min_eff = max(tx_h, 0.5)
    r2 = r * r

    def ray(ex, ey):
        dx, dy = ex - c, ey - c
        steps = max(abs(dx), abs(dy))
        if steps == 0:
            return
        i = np.arange(1, steps + 1)
        fx, fy = c + dx / steps * i, c + dy / steps * i
        gx, gy = np.rint(fx).astype(int), np.rint(fy).astype(int)
        inside = (gx - c) ** 2 + (gy - c) ** 2 <= r2
        if not inside.all():
            k = np.argmin(inside)  # el primero afuera: ahí termina el rayo
            i, fx, fy, gx, gy = i[:k], fx[:k], fy[:k], gx[:k], gy[:k]
        if len(i) == 0:
            return
        step_m = math.hypot(dx / steps, dy / steps) * m_per_px
        d = i * step_m
        ix = np.clip(fx.astype(int), 0, n - 2)
        iy = np.clip(fy.astype(int), 0, n - 2)
        ffx, ffy = fx - ix, fy - iy
        g = ((ground[iy, ix] * (1 - ffx) + ground[iy, ix + 1] * ffx) * (1 - ffy)
             + (ground[iy + 1, ix] * (1 - ffx) + ground[iy + 1, ix + 1] * ffx) * ffy) - d * d / (2 * K * EARTH_R)
        cls = cover[gy, gx]
        rh, rl = rx_h[cls], rx_loss[cls]
        # El filo más alto visto desde la antena ANTES de cada punto.
        s = (g + mid_h[cls] - h_tx) / d
        run = np.maximum.accumulate(s)
        best_idx = np.maximum.accumulate(np.where(s >= run, np.arange(len(s)), 0))
        prev_slope = np.concatenate([[-np.inf], run[:-1]])
        prev_d = np.concatenate([[0.0], d[best_idx][:-1]])
        los = (g + rh - h_tx) / d
        with np.errstate(divide="ignore", invalid="ignore"):
            d1, d2 = prev_d, d - prev_d
            h = (prev_slope - los) * d1
            v = h * np.sqrt(2 * d / (lam * d1 * d2))
        v = np.where(prev_d > 0, v, -10.0)
        diff = np.where(v <= -0.78, 0.0, 6.9 + 20 * np.log10(np.sqrt((v - 0.1) ** 2 + 1) + v - 0.1))
        fspl = 20 * np.log10(d / 1000) + fspl_const
        h_eff = np.maximum(min_eff, h_tx - g)
        plane = 40 * np.log10(d) - 20 * np.log10(h_eff) - 20 * np.log10(rh)
        m = (eirp - np.maximum(fspl, plane) - diff - rl - sens).astype(np.float32)
        np.maximum.at(margin, (gy, gx), m)

    for k in range(n):
        ray(k, 0); ray(k, n - 1); ray(0, k); ray(n - 1, k)

    yy, xx = np.mgrid[0:n, 0:n]
    inside = (xx - c) ** 2 + (yy - c) ** 2 <= r2
    covered = inside & (margin >= 0)
    rgb = cmr_rgb(0.16 + 0.76 * np.clip(margin / FULL_SCALE_DB, 0, 1))
    alpha = np.where(covered, 0x9C, 0).astype(np.uint8)
    img = np.dstack([rgb.astype(np.uint8), alpha])
    buf = io.BytesIO()
    Image.fromarray(img, "RGBA").save(buf, "PNG", compress_level=6)  # optimize tardaba 1 s más
    north, west = lat_lon_of_px(x0, y0)
    south, east = lat_lon_of_px(x0 + n, y0 + n)
    return {"png": buf.getvalue(), "north": north, "west": west, "south": south, "east": east,
            "coveredPct": int(covered.sum() * 100 / max(1, inside.sum())), "usedCover": any_cover,
            "radiusM": COVER_RADIUS_M}
