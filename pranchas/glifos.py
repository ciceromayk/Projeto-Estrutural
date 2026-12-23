"""Separa os traços do PDF em símbolos e descreve o formato de cada um.

O TQS plota o texto como segmentos de reta, sem camada de texto. Cada caractere
tem sempre o mesmo traçado, então basta comparar o formato com um dicionário.
"""
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

GRADE = 16
MAIOR_SIMBOLO = 34.0   # pt; acima disto é desenho, não letra
TOLERANCIA = 0.3       # pt


@dataclass
class Simbolo:
    x0: float
    y0: float
    x1: float
    y1: float
    largura: float          # espessura da pena
    segmentos: np.ndarray   # (n, 4)

    @property
    def w(self):
        return self.x1 - self.x0

    @property
    def h(self):
        return self.y1 - self.y0


class _Uniao:
    def __init__(self, n):
        self.p = list(range(n))

    def raiz(self, i):
        while self.p[i] != i:
            self.p[i] = self.p[self.p[i]]
            i = self.p[i]
        return i

    def unir(self, a, b):
        self.p[self.raiz(a)] = self.raiz(b)


def _dist_ponto_seg(px, py, s):
    x0, y0, x1, y1 = s
    dx, dy = x1 - x0, y1 - y0
    d2 = dx * dx + dy * dy
    t = 0.0 if d2 == 0 else max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / d2))
    return ((px - x0 - t * dx) ** 2 + (py - y0 - t * dy) ** 2) ** 0.5


def _tocam(a, b):
    if (min(a[0], a[2]) - TOLERANCIA > max(b[0], b[2])
            or min(b[0], b[2]) - TOLERANCIA > max(a[0], a[2])
            or min(a[1], a[3]) - TOLERANCIA > max(b[1], b[3])
            or min(b[1], b[3]) - TOLERANCIA > max(a[1], a[3])):
        return False

    def lado(s, x, y):
        return (s[2] - s[0]) * (y - s[1]) - (s[3] - s[1]) * (x - s[0])

    if (lado(a, b[0], b[1]) * lado(a, b[2], b[3]) < 0
            and lado(b, a[0], a[1]) * lado(b, a[2], a[3]) < 0):
        return True
    return min(_dist_ponto_seg(a[0], a[1], b), _dist_ponto_seg(a[2], a[3], b),
               _dist_ponto_seg(b[0], b[1], a), _dist_ponto_seg(b[2], b[3], a)) <= TOLERANCIA


def segmentos_da_pagina(pagina):
    """{espessura: [(x0, y0, x1, y1)]} com y crescendo para baixo."""
    grupos = defaultdict(list)
    for obj in list(pagina.lines) + list(pagina.curves):
        pts = obj["pts"]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if abs(ax - bx) <= MAIOR_SIMBOLO and abs(ay - by) <= MAIOR_SIMBOLO:
                grupos[round(obj["linewidth"], 2)].append((ax, ay, bx, by))
    return grupos


def _componentes(segs):
    celula = 4.0
    grade = defaultdict(list)
    u = _Uniao(len(segs))
    for i, s in enumerate(segs):
        xs = range(int((min(s[0], s[2]) - TOLERANCIA) // celula),
                   int((max(s[0], s[2]) + TOLERANCIA) // celula) + 1)
        ys = range(int((min(s[1], s[3]) - TOLERANCIA) // celula),
                   int((max(s[1], s[3]) + TOLERANCIA) // celula) + 1)
        for cx in xs:
            for cy in ys:
                for j in grade[cx, cy]:
                    if u.raiz(i) != u.raiz(j) and _tocam(s, segs[j]):
                        u.unir(i, j)
                grade[cx, cy].append(i)
    comps = defaultdict(list)
    for i, s in enumerate(segs):
        comps[u.raiz(i)].append(s)
    return list(comps.values())


def simbolos(grupos):
    saida = []
    for largura, segs in grupos.items():
        for comp in _componentes(segs):
            a = np.array(comp, dtype=float)
            x0, x1 = a[:, [0, 2]].min(), a[:, [0, 2]].max()
            y0, y1 = a[:, [1, 3]].min(), a[:, [1, 3]].max()
            if max(x1 - x0, y1 - y0) <= MAIOR_SIMBOLO:
                saida.append(Simbolo(x0, y0, x1, y1, largura, a))
    return saida


def descritor(segmentos):
    """Imagem borrada GRADE x GRADE do traçado, mantendo a proporção."""
    a = np.asarray(segmentos, dtype=float)
    x0, x1 = a[:, [0, 2]].min(), a[:, [0, 2]].max()
    y0, y1 = a[:, [1, 3]].min(), a[:, [1, 3]].max()
    lado = max(x1 - x0, y1 - y0, 1e-6)
    passo = lado / (GRADE * 2)
    pts = []
    for ax, ay, bx, by in a:
        n = int(max(abs(bx - ax), abs(by - ay)) / passo) + 2
        t = np.linspace(0, 1, n)
        pts.append(np.stack([ax + t * (bx - ax), ay + t * (by - ay)], axis=1))
    p = np.concatenate(pts)
    p[:, 0] = (p[:, 0] - (x0 + x1) / 2) / lado
    p[:, 1] = (p[:, 1] - (y0 + y1) / 2) / lado
    centros = (np.arange(GRADE) + 0.5) / GRADE - 0.5
    gx = np.exp(-((p[:, 0, None] - centros) * GRADE) ** 2 / 1.2)
    gy = np.exp(-((p[:, 1, None] - centros) * GRADE) ** 2 / 1.2)
    img = np.minimum(gy.T @ gx, 2.0).ravel()
    return img / (np.linalg.norm(img) or 1.0)
