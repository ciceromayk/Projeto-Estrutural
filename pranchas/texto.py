"""Reconhece os símbolos e monta as palavras, na horizontal e na vertical."""
import bisect
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pdfplumber

from .glifos import Simbolo, descritor, segmentos_da_pagina, simbolos

LIMIAR = 0.88
_DIC = json.loads((Path(__file__).parent / "glifos.json").read_text(encoding="utf-8"))
_ROTULOS = [r for r, _ in _DIC]
_MATRIZ = np.array([descritor(s) for _, s in _DIC])
_FRACOS = set("|-/()~+")   # linhas simples: só valem junto de letras ou números


@dataclass
class Palavra:
    texto: str
    x0: float
    y0: float
    x1: float
    y1: float
    vertical: bool = False
    do_arquivo: bool = False   # veio da camada de texto (PDF ou CAD), não do reconhecimento dos traços
    inclinada: bool = False    # texto em diagonal: a caixa cobre a diagonal toda, não a altura da letra

    @property
    def h(self):
        return self.y1 - self.y0

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


def _juntar_partes(itens):
    """Une partes empilhadas de um mesmo caractere: '=', ':', pingo do i, acentos."""
    itens = sorted(itens, key=lambda s: s.x0)
    usado = [False] * len(itens)
    saida = []
    for i, a in enumerate(itens):
        if usado[i]:
            continue
        for j in range(i + 1, len(itens)):
            b = itens[j]
            if b.x0 > a.x1 + 0.3:
                break
            if usado[j] or a.largura != b.largura:
                continue
            sobre = min(a.x1, b.x1) - max(a.x0, b.x0)
            menor = min(a.w, b.w)
            if sobre < 0.6 * menor - 0.05:
                continue
            vao = max(a.y0, b.y0) - min(a.y1, b.y1)
            maior = max(a.w, a.h, b.w, b.h)
            # o limite vem da parte menor, senão um traço grande "engole" um dígito vizinho
            da, db = max(a.w, a.h), max(b.w, b.h)
            menor_parte = min(da, db)
            if menor_parte > 1.3:
                limite = 0.6 * menor_parte
            else:
                limite = 0.45 * maior if maior > 1.3 else 5.0
            # dois caracteres inteiros nunca se juntam: uma das partes é traço, ponto ou acento
            # o til não é unido à letra; '=', ':' e pingos têm partes retas ou minúsculas
            if min(a.h, b.h) > 0.45 * maior:
                continue
            if any(x.w > 1.3 and 0.4 < x.h < 0.45 * x.w for x in (a, b)):
                continue
            if vao <= 0 or vao > limite:
                continue
            a = Simbolo(min(a.x0, b.x0), min(a.y0, b.y0), max(a.x1, b.x1),
                        max(a.y1, b.y1), a.largura, np.vstack([a.segmentos, b.segmentos]))
            usado[j] = True
        saida.append(a)
    return saida


def _classificar(s, cache):
    """(rótulo, semelhança) ou None."""
    d = descritor(s.segmentos)
    chave = (np.round(d * 40).astype(np.int8)).tobytes()
    if chave not in cache:
        sim = _MATRIZ @ d
        i = int(sim.argmax())
        cache[chave] = (_ROTULOS[i], float(sim[i])) if sim[i] >= LIMIAR else None
    return cache[chave]


def _composto(s):
    """Símbolos formados por partes separadas, reconhecidos pela geometria."""
    a = s.segmentos
    horiz = np.abs(a[:, 1] - a[:, 3]) < 0.3
    if horiz.all() and s.h > 0.8 and s.w > 1.5 and len(np.unique(np.round(a[:, 1]))) >= 2 and s.h < s.w * 1.2:
        return "="
    if s.w < 1.3 and s.h > 2.5 and s.h < 9 and len(a) >= 4:
        ys = np.sort(np.concatenate([a[:, 1], a[:, 3]]))
        k = int(np.diff(ys).argmax())
        # ':' tem duas partes miúdas; o 'i' minúsculo tem pingo e haste alta
        if np.diff(ys)[k] > 0.45 * s.h and max(ys[k] - ys[0], ys[-1] - ys[k + 1]) < 0.3 * s.h:
            return ":"
    return None


_DESCEM = set("PGQJY")   # minúsculas com perna abaixo da linha (o dicionário as rotula em maiúscula)


def _bases(fortes):
    """Linha de base de cada caractere. A perna de 'p', 'g', 'q', 'j' e 'y' desce abaixo dela:
    vale a base da letra vizinha que começa na mesma altura e é mais baixa."""
    base = {id(s): s.y1 for s, _ in fortes}
    xs = [s.x0 for s, _ in fortes]   # fortes vem ordenado por x0
    for s, r in fortes:
        if r not in _DESCEM:
            continue
        de, ate = bisect.bisect_left(xs, s.x0 - 1.5 * s.h), bisect.bisect_right(xs, s.x1 + 1.5 * s.h)
        for t, _ in fortes[de:ate]:
            if (t is not s and abs(t.y0 - s.y0) <= 0.15 * s.h and t.h < 0.85 * s.h
                    and s.y0 + 0.5 * s.h < t.y1 < s.y1 - 0.15 * s.h
                    and max(t.x0 - s.x1, s.x0 - t.x1) <= 1.2 * t.h):
                base[id(s)] = t.y1
                break
    return base


def _linhas(itens):
    """Agrupa caracteres de mesma linha de base em palavras."""
    fortes = sorted((g for g in itens if g[1] not in _FRACOS and g[1] not in ".=:"),
                    key=lambda g: g[0].x0)
    base = _bases(fortes)
    linhas = []
    for s, r in fortes:
        b = base[id(s)]
        for ln in reversed(linhas):
            h = ln["h"]
            if (abs(b - ln["base"]) <= 0.22 * h and 0.55 <= s.h / h <= 1.6
                    and -0.3 * h <= s.x0 - ln["x1"] <= 0.95 * h):
                ln["g"].append((s, r))
                ln["x1"] = max(ln["x1"], s.x1)
                ln["h"] = max(h, s.h)
                break
        else:
            linhas.append({"g": [(s, r)], "base": b, "h": max(s.h, 0.1), "x1": s.x1})
    # pontuação e traços entram na linha que os contém
    for s, r in (g for g in itens if g[1] in _FRACOS or g[1] in ".=:"):
        melhor, dist = None, None
        for ln in linhas:
            h = ln["h"]
            x0 = min(g[0].x0 for g in ln["g"])
            meio = (s.y0 + s.y1) / 2
            if not (ln["base"] - 1.2 * h <= meio <= ln["base"] + 0.25 * h) or s.h > 1.6 * h:
                continue
            d = max(x0 - s.x1, s.x0 - ln["x1"], 0)
            if d <= 0.95 * h and (dist is None or d < dist):
                melhor, dist = ln, d
        if melhor:
            melhor["g"].append((s, r))
            melhor["x1"] = max(melhor["x1"], s.x1)
    # reúne pedaços separados só por pontuação
    linhas.sort(key=lambda l: min(g[0].x0 for g in l["g"]))
    unidas = []
    for ln in linhas:
        x0 = min(g[0].x0 for g in ln["g"])
        for u in reversed(unidas):
            h = max(u["h"], ln["h"])
            if (abs(u["base"] - ln["base"]) <= 0.22 * h and 0.55 <= ln["h"] / u["h"] <= 1.8
                    and -0.5 * h <= x0 - u["x1"] <= 0.95 * h):
                u["g"] += ln["g"]
                u["x1"] = max(u["x1"], ln["x1"])
                u["h"] = h
                break
        else:
            unidas.append(ln)
    return unidas


def _montar(ln):
    g = sorted(ln["g"], key=lambda g: g[0].x0)
    # fonte de largura fixa: mede o espaço entre centros, não entre bordas. Numa palavra só de
    # minúsculas a altura é menor que o passo entre letras: a referência é o maior dos dois
    # o menor passo é a largura de uma letra; maior que 1,6 altura, só há espaços entre elas
    # com um só intervalo não se sabe se é passo ou espaço: exige ao menos dois
    centros = [(s.x0 + s.x1) / 2 for s, r in g if r.isalnum()]
    passos = [b - a for a, b in zip(centros, centros[1:])]
    passo = min(passos) if len(passos) >= 2 else 0
    ref = passo if ln["h"] < passo <= 1.6 * ln["h"] else ln["h"]
    texto, ant = "", None
    for s, r in g:
        centro = (s.x0 + s.x1) / 2
        if ant is not None and centro - ant > 1.5 * ref:
            texto += " "
        if r != "~":
            texto += r
        ant = centro
    return texto, g


def _ajustar(texto):
    """Resolve 0 x O pelo contexto."""
    saida = []
    for tok in texto.split(" "):
        t = list(tok)
        for i, c in enumerate(t):
            viz = (t[i - 1] if i else "") + (t[i + 1] if i + 1 < len(t) else "")
            viz = "".join(v for v in viz if v.isalnum())
            letras = sum(v.isalpha() and v != "O" for v in viz)
            if c == "O" and any(v.isdigit() for v in viz):
                t[i] = "0"
            elif c == "0" and viz and letras == len(viz):
                t[i] = "O"
        saida.append("".join(t))
    return " ".join(saida)


def _passada(todos, vertical, cache):
    if vertical:   # leitura de baixo para cima: x' = -y, y' = x
        todos = [Simbolo(-s.y1, s.x0, -s.y0, s.x1, s.largura,
                         np.stack([-s.segmentos[:, 1], s.segmentos[:, 0],
                                   -s.segmentos[:, 3], s.segmentos[:, 2]], axis=1))
                 for s in todos]
    reconhecidos = []
    for s in _juntar_partes(todos):
        r = _composto(s)
        if r:
            reconhecidos.append((s, r, 1.0))
        elif max(s.w, s.h) < 1.3:
            reconhecidos.append((s, ".", 1.0))
        else:
            c = _classificar(s, cache)
            if c:
                reconhecidos.append((s, c[0], c[1]))
    sims = {id(s): p for s, _, p in reconhecidos}
    palavras = []
    for ln in _linhas([(s, r) for s, r, _ in reconhecidos]):
        texto, g = _montar(ln)
        n = sum(c.isalnum() for c in texto)
        # símbolos redondos empilhados não são texto em pé
        if vertical and set(texto) <= set("ØO0 |-()."):
            continue
        if not n:
            continue
        x0, y0 = min(s.x0 for s, _ in g), min(s.y0 for s, _ in g)
        x1, y1 = max(s.x1 for s, _ in g), max(s.y1 for s, _ in g)
        if vertical:
            x0, y0, x1, y1 = y0, -x1, y1, -x0
        # nota pela qualidade do traçado: texto lido na orientação certa casa quase exato
        nota = sum(max(0.0, sims[id(s)] - 0.9) * 10 for s, r in g
                   if r not in _FRACOS and r not in ".=:")
        if vertical:
            nota = nota * 0.95 - (0.5 if n == 1 else 0)
        fortes = [sims[id(s)] for s, r in g if r.isalnum()]
        firme = not vertical and len(fortes) >= 3 and sum(fortes) / len(fortes) >= 0.965
        palavras.append((Palavra(_ajustar(texto), x0, y0, x1, y1, vertical), (firme, nota), g))
    return palavras


# chamada de armadura escrita ao longo da barra: '12 N4 Ø 8 C=625'
_CHAMADA_INCLINADA = re.compile(r"^(?:\d+X)?\d+N\d+Ø\d")   # forma sem espaços


def _angulos_das_barras(pagina, minimo=800.0, maximo=8):
    """Direções de leitura das barras inclinadas, com as linhas de cada uma: soma do comprimento
    das linhas longas por grau."""
    soma, linhas = {}, {}
    for obj in list(pagina.lines) + list(pagina.curves):
        pts = obj["pts"]
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if math.hypot(bx - ax, by - ay) > 40:
                a = round(math.degrees(math.atan2(by - ay, bx - ax))) % 180
                if min(a % 90, 90 - a % 90) > 2:
                    soma[a] = soma.get(a, 0) + math.hypot(bx - ax, by - ay)
                    linhas.setdefault(a, []).append((ax, ay, bx, by))
    saida = []
    for a, total in sorted(soma.items(), key=lambda t: -t[1])[:maximo]:
        if total < minimo:
            break
        segs = np.array(sum((linhas.get(v, []) for v in (a - 1, a, a + 1)), []), dtype=float)
        t = a - 180 if a > 90 else a   # leitura da esquerda para a direita
        saida.append((t, segs))
        if abs(t) > 45:   # quase em pé: pode ser lida de baixo para cima ou de cima para baixo
            saida.append((t - 180 if t > 0 else t + 180, segs))
    return saida


def _perto(todos, segs, raio=25.0):
    """Símbolos a menos de 'raio' de alguma das linhas: o texto da chamada corre junto da barra."""
    if not todos:
        return []
    c = np.array([((s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2) for s in todos])
    a, d = segs[:, :2], segs[:, 2:] - segs[:, :2]
    perto = np.zeros(len(c), dtype=bool)
    for i in range(0, len(segs), 200):
        ai, di = a[i:i + 200], d[i:i + 200]
        rel = c[:, None, :] - ai[None]
        u = np.clip((rel * di[None]).sum(-1) / np.maximum((di * di).sum(-1), 1e-9)[None], 0, 1)
        dist = np.hypot(*(rel - u[..., None] * di[None]).transpose(2, 0, 1))
        perto |= (dist <= raio).any(1)
    return [s for s, p in zip(todos, perto) if p]


def _girar(todos, graus):
    """Gira o desenho para que a direção 'graus' fique na horizontal."""
    c, s = math.cos(math.radians(graus)), math.sin(math.radians(graus))
    saida = []
    for simb in todos:
        a = simb.segmentos
        xs = np.stack([a[:, 0] * c + a[:, 1] * s, a[:, 2] * c + a[:, 3] * s], axis=1)
        ys = np.stack([-a[:, 0] * s + a[:, 1] * c, -a[:, 2] * s + a[:, 3] * c], axis=1)
        seg = np.stack([xs[:, 0], ys[:, 0], xs[:, 1], ys[:, 1]], axis=1)
        saida.append(Simbolo(xs.min(), ys.min(), xs.max(), ys.max(), simb.largura, seg))
    return saida


def _frases_giradas(palavras):
    """Junta as palavras de uma passada girada em frases, no referencial girado."""
    frases = []
    for p in sorted(palavras, key=lambda p: p.x0):
        for f in reversed(frases):
            m = max(p.h, f["h"])
            if abs(p.y1 - f["base"]) <= 0.3 * m and -0.5 * m <= p.x0 - f["fim"] <= 2.2 * m:
                f["p"].append(p)
                f["fim"], f["h"], f["base"] = max(f["fim"], p.x1), m, p.y1
                break
        else:
            frases.append({"p": [p], "fim": p.x1, "h": p.h, "base": p.y1})
    return [f["p"] for f in frases]


def _inclinadas(pagina, todos, palavras):
    """Chamadas ao longo de barras inclinadas. Substituem as leituras soltas que ocupavam o lugar."""
    novas = []
    for graus, segs in _angulos_das_barras(pagina):
        c, s = math.cos(math.radians(graus)), math.sin(math.radians(graus))
        for ps in _frases_giradas([p for p, _, _ in _passada(_girar(_perto(todos, segs), graus), False, {})]):
            texto = " ".join(p.texto for p in ps)
            if not _CHAMADA_INCLINADA.match(re.sub(r"\s", "", texto)):
                continue
            x0, y0 = min(p.x0 for p in ps), min(p.y0 for p in ps)
            x1, y1 = max(p.x1 for p in ps), max(p.y1 for p in ps)
            cantos = [(x * c - y * s, x * s + y * c) for x in (x0, x1) for y in (y0, y1)]
            caixa = (min(x for x, _ in cantos), min(y for _, y in cantos),
                     max(x for x, _ in cantos), max(y for _, y in cantos))
            novas.append((texto, caixa, (graus, x0, y0, x1, y1)))
    def dentro(p, ref):
        graus, x0, y0, x1, y1 = ref
        c, s = math.cos(math.radians(graus)), math.sin(math.radians(graus))
        cx, cy = (p.x0 + p.x1) / 2, (p.y0 + p.y1) / 2
        x, y = cx * c + cy * s, -cx * s + cy * c
        folga = 0.3 * (y1 - y0)
        return x0 - folga <= x <= x1 + folga and y0 - folga <= y <= y1 + folga

    # o mesmo texto lido em ângulos vizinhos: fica a leitura mais longa. Chamadas paralelas e
    # vizinhas têm caixas retas que se cruzam: vale o retângulo girado
    novas.sort(key=lambda n: -len(n[0]))
    aceitas = []
    for texto, caixa, ref in novas:
        centro = Palavra("", *caixa)
        if any(dentro(centro, r) for _, _, r in aceitas):
            continue
        aceitas.append((texto, caixa, ref))
    if not aceitas:
        return palavras

    # onde a leitura em pé ou deitada já achou uma posição ('N14'), ela fica: a inclinação é pequena
    aceitas = [a for a in aceitas
               if not any(dentro(p, a[2]) and re.search(r"N\d", p.texto) for p in palavras)]
    saida = [p for p in palavras if not any(dentro(p, ref) for _, _, ref in aceitas)]
    saida += [Palavra(texto, *caixa, False, False, True) for texto, caixa, _ in aceitas]
    return saida


def ler_palavras(pagina):
    todos = simbolos(segmentos_da_pagina(pagina))
    cache = {}
    horizontais = _passada(todos, False, cache)
    verticais = _passada(todos, True, cache)
    # cada traço pertence a uma só palavra: fica a leitura mais longa
    usados, saida = [], []
    grade = {}
    for p, nota, _ in sorted(horizontais + verticais, key=lambda t: (not t[1][0], -t[1][1])):
        cel = [(i, j) for i in range(int(p.x0 // 20), int(p.x1 // 20) + 1)
               for j in range(int(p.y0 // 20), int(p.y1 // 20) + 1)]
        conflito = False
        for c in cel:
            for q in grade.get(c, []):
                ox = min(p.x1, q.x1) - max(p.x0, q.x0)
                oy = min(p.y1, q.y1) - max(p.y0, q.y0)
                if ox > 0.5 and oy > 0.5:
                    conflito = True
        if not conflito:
            saida.append(p)
            for c in cel:
                grade.setdefault(c, []).append(p)
    return _inclinadas(pagina, todos, saida)


def _angulo(c):
    a, b = c["matrix"][:2]
    return math.degrees(math.atan2(b, a))


def _inclinado(c):
    resto = abs(_angulo(c)) % 90
    return 3 < resto < 87


def _linhas_inclinadas(chars):
    """Texto escrito ao longo de uma barra inclinada vira uma frase só ('N15 17 Ø 10 C/8 C=491')."""
    grupos = {}
    for c in chars:
        grupos.setdefault(round(_angulo(c) / 2) * 2, []).append(c)
    saida = []
    for ang, cs in grupos.items():
        dx, dy = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        linhas = []
        # origem do caractere (e, f): ao longo da linha e na perpendicular
        for c in sorted(cs, key=lambda c: -dy * c["matrix"][4] + dx * c["matrix"][5]):
            normal = -dy * c["matrix"][4] + dx * c["matrix"][5]
            if linhas and abs(normal - linhas[-1][0]) < 0.4 * c["size"]:
                linhas[-1][1].append(c)
            else:
                linhas.append([normal, [c]])
        for _, lcs in linhas:
            lcs.sort(key=lambda c: dx * c["matrix"][4] + dy * c["matrix"][5])
            texto, fim = "", None
            for c in lcs:
                ini = dx * c["matrix"][4] + dy * c["matrix"][5]
                if fim is not None and ini - fim > 0.35 * c["size"]:
                    # palavras distantes na mesma reta são rótulos diferentes
                    if ini - fim > 3 * c["size"]:
                        saida.append(_palavra_inclinada(texto, usados))
                        texto = ""
                    else:
                        texto += " "
                if not texto:
                    usados = []
                texto += c["text"]
                usados.append(c)
                fim = ini + c["size"] * 0.62
            saida.append(_palavra_inclinada(texto, usados))
    return [p for p in saida if p.texto.strip()]


def _palavra_inclinada(texto, cs):
    return Palavra(texto, min(c["x0"] for c in cs), min(c["top"] for c in cs),
                   max(c["x1"] for c in cs), max(c["bottom"] for c in cs), do_arquivo=True, inclinada=True)


def _texto_do_arquivo(pagina):
    """Palavras da camada de texto do PDF, quando o programa de plotagem grava uma."""
    saida = _linhas_inclinadas([c for c in pagina.chars if _inclinado(c)])
    for vertical in (False, True):
        parte = pagina.filter(lambda o: o.get("object_type") != "char"
                              or (o["upright"] is not vertical and not _inclinado(o)))
        opcoes = {"x_tolerance": 2, "y_tolerance": 2}
        if vertical:
            opcoes.update(line_dir_rotated="ltr", char_dir_rotated="btt")
        saida += [Palavra(w["text"], w["x0"], w["top"], w["x1"], w["bottom"], vertical, True)
                  for w in parte.extract_words(**opcoes)]
    return saida


def _sobrepoe(traco, p):
    """Verdadeiro se a maior parte da palavra lida nos traços já veio no texto do arquivo.

    Uma cota que só cruza um rótulo não o apaga.
    """
    ox = min(traco.x1, p.x1) - max(traco.x0, p.x0)
    oy = min(traco.y1, p.y1) - max(traco.y0, p.y0)
    area = max(traco.x1 - traco.x0, 0.5) * max(traco.h, 0.5)
    return ox > 0 and oy > 0 and ox * oy > 0.5 * area


def combinar(do_arquivo, dos_tracos):
    """Há pranchas com texto e, ao mesmo tempo, rótulos desenhados em traços."""
    grade = {}
    for p in do_arquivo:
        for i in range(int(p.x0 // 50), int(p.x1 // 50) + 1):
            for j in range(int(p.y0 // 50), int(p.y1 // 50) + 1):
                grade.setdefault((i, j), []).append(p)
    # traços de linhas de chamada e cotas lidos como '1-|' ou '--||R' só atrapalham
    dos_tracos = [q for q in dos_tracos if not (re.fullmatch(r"[-|/\\.JR1_~ ]+", q.texto) and re.search(r"[-|]", q.texto))]
    extras = [q for q in dos_tracos
              if not any(_sobrepoe(q, p)
                         for i in range(int(q.x0 // 50), int(q.x1 // 50) + 1)
                         for j in range(int(q.y0 // 50), int(q.y1 // 50) + 1)
                         for p in grade.get((i, j), []))]
    return do_arquivo + extras


def contar_paginas(caminho):
    with pdfplumber.open(caminho) as pdf:
        return len(pdf.pages)


def abrir(caminho, numero=1):
    """(largura, altura, palavras) da página."""
    with pdfplumber.open(caminho) as pdf:
        pagina = pdf.pages[numero - 1]
        palavras = ler_palavras(pagina)
        if len(pagina.chars) > 500:
            palavras = combinar(_texto_do_arquivo(pagina), palavras)
        return pagina.width, pagina.height, palavras
