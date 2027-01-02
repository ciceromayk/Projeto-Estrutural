"""Consultas sobre as palavras de uma folha."""
import re
import unicodedata

from .texto import Palavra


def chave(texto):
    """Forma de comparação: sem acento, espaço ou ponto, e com O igual a 0."""
    t = unicodedata.normalize("NFD", texto.upper())
    t = "".join(c for c in t if not unicodedata.combining(c))
    return re.sub(r"[\s.|]", "", t).replace("O", "0")


def unir(palavras, vao=2.2):
    """Junta palavras vizinhas da mesma linha em frases."""
    # a linha inclinada já vem montada; a altura da sua caixa não serve de medida para juntar vizinhos
    saida = [Palavra(p.texto, p.x0, p.y0, p.x1, p.y1, p.vertical, p.do_arquivo, True)
             for p in palavras if p.inclinada]
    palavras = [p for p in palavras if not p.inclinada]
    for vertical in (False, True):
        itens = [p for p in palavras if p.vertical == vertical or p.texto == "Ø"]
        if vertical:   # no referencial do texto: avanço = -y, linha = x
            itens.sort(key=lambda p: -p.y1)
            ref = [(-p.y1, -p.y0, p.x0, p.x1, p) for p in itens]
        else:
            itens.sort(key=lambda p: p.x0)
            ref = [(p.x0, p.x1, p.y0, p.y1, p) for p in itens]
        frases = []
        for a0, a1, b0, b1, p in ref:
            h = b1 - b0
            # 'Ø', '.', '-' têm altura própria; e lida dos traços a altura é a da tinta, que varia de palavra
            # para palavra ('=' baixo, 'Ø' alto): a medida só vale para o texto do arquivo, com a altura da fonte
            sinal = (len(p.texto) == 1 and not p.texto.isalnum()) or not p.do_arquivo
            for f in reversed(frases):
                m = max(h, f["h"])
                # rótulo grande de laje ou peça ('L4', 'L1A') passando por cima de uma chamada não entra nela
                # (comparado com a última palavra: num carimbo a letra muda aos poucos ao longo da linha)
                if not sinal and f["ult"] and max(h, f["ult"]) > 1.4 * max(min(h, f["ult"]), 0.1):
                    continue
                if abs(b1 - f["base"]) <= 0.3 * m and -0.5 * m <= a0 - f["fim"] <= vao * m:
                    # encostadas no texto do arquivo são a mesma palavra partida: 'N3' + '4' = 'N34'
                    f["sep"].append("" if p.do_arquivo and f["p"][-1].do_arquivo
                                    and abs(a0 - f["fim"]) <= 0.05 * m else " ")
                    f["p"].append(p)
                    f["fim"] = max(f["fim"], a1)
                    if 0.75 <= h / max(f["h"], 0.1) <= 1.33:
                        f["base"] = b1   # chamada ao longo de barra pouco inclinada: a base sobe aos poucos
                    f["h"] = m
                    if not sinal:
                        f["ult"] = h
                    break
            else:
                frases.append({"p": [p], "sep": [""], "fim": a1, "base": b1, "h": h, "ult": None if sinal else h})
        for f in frases:
            ps = f["p"]
            if vertical and not any(p.vertical for p in ps):
                continue
            saida.append(Palavra("".join(s + p.texto for s, p in zip(f["sep"], ps)), min(p.x0 for p in ps),
                                 min(p.y0 for p in ps), max(p.x1 for p in ps),
                                 max(p.y1 for p in ps), vertical))
    return saida


class Folha:
    def __init__(self, nome, largura, altura, palavras, pagina=1):
        self.pagina = pagina   # da segunda em diante, número e revisão no nome do arquivo são de outra prancha
        self.nome, self.largura, self.altura = nome, largura, altura
        # com texto no arquivo, não achar um rótulo é ausência; lido dos traços, pode ser falha de leitura
        self.com_texto = sum(p.do_arquivo for p in palavras) > 0.5 * max(len(palavras), 1)
        if self.com_texto:
            # a barra desenhada ao lado da chamada, lida dos traços como 'I|', não é texto
            palavras = [p for p in palavras if p.do_arquivo or not re.fullmatch(r"[Il1]*\|[Il1|]*", p.texto)]
        self.palavras = palavras
        self.frases = unir(palavras)
        self.tudo = chave(" ".join(f.texto for f in self.frases))

    def achar(self, padrao, onde=None):
        """Frases cuja chave casa com o padrão (escrito já na forma de chave)."""
        r = re.compile(padrao)
        return [f for f in (onde if onde is not None else self.frases) if r.search(chave(f.texto))]

    def linhas(self, x0, y0, x1, y1):
        """Palavras horizontais de uma região, agrupadas por linha."""
        ps = sorted((p for p in self.palavras if not p.vertical and x0 <= p.cx <= x1
                     and y0 <= p.cy <= y1), key=lambda p: p.cy)
        linhas = []
        for p in ps:
            if linhas and p.cy - linhas[-1][-1].cy <= 0.6 * max(p.h, 4):
                linhas[-1].append(p)
            else:
                linhas.append([p])
        return [sorted(l, key=lambda p: p.x0) for l in linhas]
