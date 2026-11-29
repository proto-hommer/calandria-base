// Coordenadas escritas en un mensaje, para tocarlas y verlas en el mapa. Los mismos formatos que
// CalandriApp (mesh/Coords.kt) y los MK:
//   -31.459328, -64.305152 · -31,4593 -64,3051 (coma decimal) · 31.4593 S 64.3051 O
//   31°27'33.6"S 64°18'18.5"W · geo:lat,lon · links de Google Maps y OpenStreetMap
// Los decimales piden 3 cifras o más y los valores tienen que caer en rango (no confunde horas,
// frecuencias ni alturas).
(function () {
  const NUM = String.raw`[-+]?\d{1,3}`;
  const num = (s) => parseFloat(String(s).replace(",", "."));
  const check = (lat, lon) => (Math.abs(lat) <= 90 && Math.abs(lon) <= 180 && !(lat === 0 && lon === 0) ? [lat, lon] : null);
  const pair = (m, a, b) => check(num(m[a]), num(m[b]));
  const dms = (d, mi, s) => +d + +mi / 60 + (s ? num(s) : 0) / 3600;
  const W = (h) => /[OW]/i.test(h);
  const P = [
    [/geo:([-+]?\d{1,2}(?:\.\d+)?),([-+]?\d{1,3}(?:\.\d+)?)/g, (m) => pair(m, 1, 2)],
    [/https?:\/\/\S*?(?:[?&](?:q|ll|query|daddr|destination)=|@|\/place\/)([-+]?\d{1,2}\.\d+),\s*([-+]?\d{1,3}\.\d+)\S*/g, (m) => pair(m, 1, 2)],
    [/https?:\/\/\S*?mlat=([-+]?\d{1,2}\.\d+)&mlon=([-+]?\d{1,3}\.\d+)\S*/g, (m) => pair(m, 1, 2)],
    [/https?:\/\/\S*?#map=\d{1,2}\/([-+]?\d{1,2}\.\d+)\/([-+]?\d{1,3}\.\d+)\S*/g, (m) => pair(m, 1, 2)],
    [/(\d{1,2})\s*°\s*(\d{1,2})\s*['′’]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*(?:["″”]|''))?\s*([NSns])[\s,;]+(\d{1,3})\s*°\s*(\d{1,2})\s*['′’]\s*(?:(\d{1,2}(?:[.,]\d+)?)\s*(?:["″”]|''))?\s*([EOWeow])/g,
      (m) => check(dms(m[1], m[2], m[3]) * (/s/i.test(m[4]) ? -1 : 1), dms(m[5], m[6], m[7]) * (W(m[8]) ? -1 : 1))],
    [/(\d{1,2}[.,]\d{3,})\s*°?\s*([NSns])[\s,;]+(\d{1,3}[.,]\d{3,})\s*°?\s*([EOWeow])/g,
      (m) => check(num(m[1]) * (/s/i.test(m[2]) ? -1 : 1), num(m[3]) * (W(m[4]) ? -1 : 1))],
    [new RegExp(String.raw`(?<![\w.,])(${NUM}\.\d{3,})\s*(?:[,;/]\s*|\s+)(${NUM}\.\d{3,})(?![\w.])`, "g"), (m) => pair(m, 1, 2)],
    [new RegExp(String.raw`(?<![\w.,])(${NUM},\d{3,})(?:\s*[;/]\s*|,\s+|\s+)(${NUM},\d{3,})(?![\w,])`, "g"), (m) => pair(m, 1, 2)],
  ];
  // [{start, end, lat, lon}], sin superponerse, en orden.
  window.findCoords = function (text) {
    const hits = [];
    for (const [re, conv] of P) {
      re.lastIndex = 0;
      for (const m of text.matchAll(re)) {
        const s = m.index, e = m.index + m[0].length;
        if (hits.some((h) => s < h.end && h.start < e)) continue;
        const c = conv(m);
        if (c) hits.push({ start: s, end: e, lat: c[0], lon: c[1] });
      }
    }
    return hits.sort((a, b) => a.start - b.start);
  };
})();
