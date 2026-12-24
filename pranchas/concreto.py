"""Quadro de especificação do concreto e corte esquemático de fck."""
import re

from .achados import CONFORME, DIVERGENTE, Achado, caixa

G = "Concreto"
FIM = 10 ** 6   # "ao topo" / "do subsolo"


def faixa(texto):
    """(primeiro, último) pavimento de '6º AO 15º PAV.TIPO', '21ºPAV.TIPO AO TOPO' etc."""
    partes = re.split(r"\bAO\b", texto.upper())
    if len(partes) != 2:
        return None
    ini, fim = partes
    n_ini = re.search(r"(\d+)\s*[ºOo°]", ini)
    n_fim = re.search(r"(\d+)\s*[ºOo°]", fim)
    if "SUBSOLO" in ini:
        a = -FIM
    elif n_ini:
        a = int(n_ini.group(1))
    else:
        return None
    if "TOPO" in fim:
        return a, FIM
    return (a, int(n_fim.group(1))) if n_fim else None


def quadro(folha):
    """Linhas do quadro: seção, faixa de pavimentos, classe, a/c e Eci."""
    lado = [f for f in folha.frases if not f.vertical and f.x0 > folha.largura * 0.75]
    saida = []
    for c in lado:
        if not re.fullmatch(r"C\d\d", c.texto.strip()):
            continue
        na_linha = " ".join(f.texto for f in lado if abs(f.cy - c.cy) < 0.5 * c.h and f.x0 > c.x1)
        ac = re.search(r"A/C\s*=\s*(\d\.\d+)", na_linha)
        eci = re.search(r"=\s*(\d+)\s*GPa", na_linha, re.I)
        if not (ac or eci):   # 'C12' sem a/c nem módulo é cabo de protensão, não classe
            continue
        secoes = [f for f in lado if f.y1 <= c.y0 and f.texto.strip().startswith("|")]
        abaixo = [f for f in lado if 0 <= f.y0 - c.y1 < 1.5 * c.h and -8 * c.h < f.x0 - c.x0 < 0]
        saida.append({
            "secao": max(secoes, key=lambda f: f.y1).texto.strip(" |") if secoes else "",
            "faixa": min(abaixo, key=lambda f: f.y0).texto.strip() if abaixo else "",
            "classe": c.texto.strip(), "ac": ac.group(1) if ac else "",
            "eci": eci.group(1) if eci else "", "caixa": caixa(c)})
    return saida


def corte(folha):
    """[(primeiro, último, fck dos pilares, frase)] anotados no corte esquemático."""
    saida = []
    for t in folha.frases:
        m = re.fullmatch(r"(\d+)\s*[ºo°]\s+AO\s+(TOPO|(\d+)\s*[ºo°](\s*PAV\.?)?)", t.texto.strip())
        if not m:
            continue
        for f in folha.frases:
            v = re.search(r"PILARES\s*:\s*F[Cc][Kk]\s*=\s*(\d+)", f.texto)
            if v and 0 <= f.y0 - t.y1 < 1.5 * t.h and abs(f.x0 - t.x0) < 2 * t.h:
                saida.append((int(m.group(1)), int(m.group(3)) if m.group(3) else FIM, int(v.group(1)), t))
                break
    return saida


def _pavimentos(a, b):
    return f"{a}º pav." if a == b else f"do {a}º ao {b}º pav."


def conferir(folha):
    no_corte = corte(folha)
    pilares = [(faixa(l["faixa"]), int(l["classe"][1:]), l) for l in quadro(folha) if "PILAR" in l["secao"].upper()]
    pilares = [p for p in pilares if p[0]]
    if not no_corte or not pilares:
        return []
    limites = [n for a, b, *_ in no_corte for n in (a, b)] + [n for f, *_ in pilares for n in f]
    topo = max(n for n in limites if n < FIM) + 1
    trechos = []
    for pav in range(1, topo + 1):
        c = next((v for v in no_corte if v[0] <= pav <= v[1]), None)
        q = next((p for p in pilares if p[0][0] <= pav <= p[0][1]), None)
        if not c or not q or c[2] == q[1]:
            continue
        par = (q[1], c[2])
        if trechos and trechos[-1][2] == par and trechos[-1][1] == pav - 1:
            trechos[-1][1] = pav
        else:
            trechos.append([pav, pav, par, c[3]])
    if not trechos:
        return [Achado(G, CONFORME, "fck dos pilares: corte esquemático igual ao quadro")]
    return [Achado(G, DIVERGENTE, f"fck dos pilares {_pavimentos(a, b)}: corte esquemático × quadro",
                   f"quadro de especificação C{q}; corte esquemático fck={c}", caixa(frase))
            for a, b, (q, c), frase in trechos]
