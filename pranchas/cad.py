"""Leitura de prancha em DXF ou DWG: os mesmos dados que se tira do PDF, mais um desenho em SVG.

Vale para o desenho plotado pelo TQS, com a folha montada no espaço do modelo em escala de papel.
DWG é convertido antes pelo LibreDWG (no navegador, pela versão em WebAssembly).
"""
import math
import re
import shutil
import subprocess
import tempfile
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
from xml.sax.saxutils import escape

from .texto import Palavra, combinar, ler_palavras

AVANCO = 0.603   # largura de um caractere, em tamanhos de fonte (Lucida Console)
CORPO = 1.37     # tamanho da fonte dividido pela altura da maiúscula


def converter_dwg(caminho, destino):
    programa = shutil.which("dwg2dxf")
    if not programa:
        raise ValueError("Para ler DWG no computador, instale o LibreDWG (comando dwg2dxf). "
                         "Sem ele, envie o DXF ou o PDF.")
    subprocess.run([programa, "-y", "-o", str(destino), str(caminho)], capture_output=True, timeout=300)
    if not destino.exists():
        raise ValueError("Não foi possível converter o DWG. Salve como DXF ou plote em PDF.")


def abrir(caminho):
    """(largura, altura, palavras, svg) de um .dxf ou .dwg."""
    caminho = Path(caminho)
    if caminho.suffix.lower() == ".dwg":
        with tempfile.TemporaryDirectory() as pasta:
            destino = Path(pasta) / "prancha.dxf"
            converter_dwg(caminho, destino)
            return _abrir_dxf(destino)
    return _abrir_dxf(caminho)


def _entidades(doc):
    """Entidades visíveis do espaço do modelo, com os blocos abertos."""
    escondidas = {c.dxf.name for c in doc.layers if c.is_off() or c.is_frozen()}

    def abrir_blocos(itens, nivel=0):
        for e in itens:
            if e.dxf.layer in escondidas:
                continue
            if e.dxftype() == "INSERT" and nivel < 8:
                yield from e.attribs
                yield from abrir_blocos(e.virtual_entities(), nivel + 1)
            else:
                yield e

    return list(abrir_blocos(doc.modelspace()))


def _cor(e, doc):
    cor = e.dxf.get("color", 256)
    if cor in (0, 256) and e.dxf.layer in doc.layers:
        cor = abs(doc.layers.get(e.dxf.layer).color)
    return cor


def _pontos(e):
    """Vértices de uma entidade de traço, em unidades do desenho."""
    from ezdxf.path import make_path
    tipo = e.dxftype()
    if tipo == "LINE":
        return [(e.dxf.start.x, e.dxf.start.y), (e.dxf.end.x, e.dxf.end.y)]
    if tipo in ("LWPOLYLINE", "POLYLINE", "ARC", "CIRCLE", "ELLIPSE", "SPLINE"):
        try:
            return [(v.x, v.y) for v in make_path(e).flattening(0.003)]
        except (TypeError, ValueError):
            return []
    return []


def _escala(dimensao):
    """Pontos de PDF por unidade do desenho, deduzida do tamanho da folha."""
    if 40 <= dimensao <= 250:      # centímetros
        return 72 / 2.54
    if 400 <= dimensao <= 2500:    # milímetros
        return 72 / 25.4
    raise ValueError("O desenho não está em escala de folha. São lidos DXF/DWG com a prancha montada no "
                     "espaço do modelo, como o TQS plota. Para outros desenhos, envie o PDF plotado.")


def _textos(e):
    """(texto, x, y da base, altura, rotação, fator de largura, alinhamento) de cada linha de texto."""
    if e.dxftype() in ("TEXT", "ATTRIB"):
        alinhamento, p1, _ = e.get_placement()
        yield (e.plain_text(), p1.x, p1.y, e.dxf.height, e.dxf.get("rotation", 0.0),
               e.dxf.get("width", 1.0), alinhamento.name)
    elif e.dxftype() == "MTEXT":
        altura, rot = e.dxf.char_height, e.get_rotation()
        a = math.radians(rot)
        ponto = e.dxf.insert
        coluna = (e.dxf.get("attachment_point", 1) - 1)
        alinhamento = ("LEFT", "CENTER", "RIGHT")[coluna % 3]
        linhas = e.plain_text().split("\n")
        topo = (0, len(linhas) * 0.8, len(linhas) * 1.6)[min(coluna // 3, 2)]
        for i, linha in enumerate(linhas):
            desce = altura * (1 + 1.6 * i - topo)
            yield linha, ponto.x + desce * math.sin(a), ponto.y - desce * math.cos(a), altura, rot, 1.0, alinhamento


def _posicionar(texto, x, y, altura, rot, fator, alinhamento, f):
    """Ponto de início na folha (y para baixo), tamanho, avanço por caractere e direção."""
    tamanho = altura * f * CORPO
    avanco = AVANCO * tamanho * fator
    a = math.radians(rot)
    dx, dy = math.cos(a), -math.sin(a)
    recuo = len(texto) * avanco * (0.5 if "CENTER" in alinhamento or alinhamento == "MIDDLE"
                                   else 1.0 if "RIGHT" in alinhamento else 0.0)
    sobe = altura * f * (1.0 if alinhamento.startswith("TOP")
                         else 0.5 if alinhamento.startswith("MIDDLE") else 0.0)
    # "para cima" do texto, na folha, é (dy, -dx)
    return x - dx * recuo - dy * sobe, y - dy * recuo + dx * sobe, tamanho, avanco, dx, dy


def _palavras(texto, x, y, tamanho, avanco, dx, dy):
    for m in re.finditer(r"\S+", texto):
        ini, fim = m.start() * avanco, m.end() * avanco
        cantos = [(x + dx * s + dy * h, y + dy * s - dx * h) for s in (ini, fim)
                  for h in (-0.2 * tamanho, 0.8 * tamanho)]
        xs, ys = [c[0] for c in cantos], [c[1] for c in cantos]
        yield Palavra(m.group(), min(xs), min(ys), max(xs), max(ys), abs(dy) > abs(dx), True)


def _abrir_dxf(caminho):
    from ezdxf import bbox, recover
    try:
        doc, _ = recover.readfile(str(caminho))
    except Exception as erro:
        raise ValueError(f"DXF ilegível: {erro}") from erro
    entidades = _entidades(doc)
    limites = bbox.extents(entidades, fast=True)
    if not limites.has_data:
        raise ValueError("O espaço do modelo está vazio. Envie o PDF plotado.")
    f = _escala(max(limites.size.x, limites.size.y))
    x_min, y_max = limites.extmin.x, limites.extmax.y
    largura, altura = limites.size.x * f, limites.size.y * f

    def na_folha(x, y):
        return (x - x_min) * f, (y_max - y) * f

    tracos, do_arquivo, desenho, textos = [], [], defaultdict(list), []
    for e in entidades:
        tipo = e.dxftype()
        if tipo in ("TEXT", "ATTRIB", "MTEXT"):
            for texto, x, y, alt, rot, fator, alinhamento in _textos(e):
                if not texto.strip() or alt <= 0:
                    continue
                pos = _posicionar(texto, *na_folha(x, y), alt, rot, fator, alinhamento, f)
                do_arquivo.extend(_palavras(texto, *pos))
                textos.append((texto, pos, _cor(e, doc)))
        elif tipo in ("SOLID", "TRACE"):
            cantos = [na_folha(v.x, v.y) for v in e.wcs_vertices()]
            desenho["cheio", _cor(e, doc)].append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in cantos) + "Z")
        else:
            pontos = [na_folha(*p) for p in _pontos(e)]
            if len(pontos) > 1:
                cor = _cor(e, doc)
                tracos.append({"pts": pontos, "linewidth": cor / 100})   # a pena do TQS é a cor
                desenho["traco", cor].append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in pontos))

    # parte do carimbo é desenhada em traços: lê pelo formato, como no PDF
    dos_tracos = ler_palavras(SimpleNamespace(lines=tracos, curves=[]))
    return largura, altura, combinar(do_arquivo, dos_tracos), _svg(largura, altura, desenho, textos)


def _tinta(cor):
    from ezdxf.colors import aci2rgb
    if not 0 < cor < 256 or cor == 7:
        return "#000"
    r, g, b = aci2rgb(cor)
    if r * 3 + g * 6 + b > 1800:   # cores claras somem no papel branco
        r, g, b = (int(v * 0.6) for v in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def _svg(largura, altura, desenho, textos):
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {largura:.0f} {altura:.0f}" '
              f'width="{largura:.0f}" height="{altura:.0f}"><rect width="100%" height="100%" fill="#fff"/>']
    for (estilo, cor), caminhos in desenho.items():
        pintura = f'fill="{_tinta(cor)}"' if estilo == "cheio" else f'fill="none" stroke="{_tinta(cor)}" stroke-width="0.6"'
        partes.append(f'<path {pintura} d="{"".join(caminhos)}"/>')
    partes.append('<g font-family="Lucida Console,DejaVu Sans Mono,monospace">')
    for texto, (x, y, tamanho, avanco, dx, dy), cor in textos:
        texto = re.sub(r"[\x00-\x1f]", " ", texto)
        angulo = math.degrees(math.atan2(dy, dx))
        partes.append(f'<text transform="translate({x:.1f} {y:.1f}) rotate({angulo:.1f})" font-size="{tamanho:.1f}" '
                      f'textLength="{len(texto) * avanco:.1f}" lengthAdjust="spacingAndGlyphs" xml:space="preserve" '
                      f'fill="{_tinta(cor)}">{escape(texto)}</text>')
    partes.append("</g></svg>")
    return "".join(partes)
