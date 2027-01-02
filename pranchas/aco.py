"""Quadro de aço, resumo de aço e confronto com as chamadas do desenho."""
import math
import re
from dataclasses import dataclass, field

from .achados import CONFORME, DIVERGENTE, NAO_VERIFICAVEL, Achado, caixa
from .folha import chave, unir
from .texto import Palavra

# massa linear nominal, kg/m (ABNT NBR 7480)
MASSA = {4.2: 0.109, 5.0: 0.154, 6.3: 0.245, 8.0: 0.395, 10.0: 0.617, 12.5: 0.963,
         16.0: 1.578, 20.0: 2.466, 25.0: 3.853, 32.0: 6.313}
TIPO = re.compile(r"^(25|50|60)[AB]$")


@dataclass
class Linha:
    pos: int
    tipo: str
    bitola: float
    quant: int
    unit: int        # None: comprimento variável ('-VAR-'), só o total é dado
    total: int
    caixa: tuple


@dataclass
class Grupo:
    nome: str
    mult: int = 1
    linhas: list = field(default_factory=list)
    caixa: tuple = None
    ordem: int = 0
    mult_ilegivel: bool = False   # '(X3)' no título com o número não lido
    titulo_desenho: object = None

    @property
    def rotulo(self):
        """Nome para o relatório: o lido, ou a ordem no quadro quando a leitura saiu truncada."""
        return self.nome if legivel(self.nome) else f"Grupo {self.ordem} do quadro (título ilegível)"


def legivel(nome):
    """Minúsculas desenhadas em traços saem como 'P OS:T: A S C O M P': letras soltas e ':' no meio."""
    palavras = nome.split()
    if not palavras:
        return False
    soltas = sum(len(w) == 1 and w.isalpha() for w in palavras)
    return not re.search(r"[A-Z]:[A-Z]", nome) and soltas <= max(1, len(palavras) // 4)


@dataclass
class Ilegivel:
    """Linha do quadro ou do resumo que não foi lida inteira, com o que se aproveitou dela (None: não lido)."""
    texto: str
    caixa: tuple
    tipo: str = None
    bitola: float = None
    pos: int = None
    grupo: int = None        # ordem do grupo no quadro
    no_resumo: bool = False

    def pode_ser(self, tipo, bitola):
        return self.tipo in (None, tipo) and self.bitola in (None, bitola)


@dataclass
class Quadro:
    x0: float
    base: float
    grupos: list
    resumo: dict     # (tipo, bitola) -> (metros, kg, caixa)
    pesos: dict      # tipo -> (kg, caixa)
    ilegiveis: list  # [Ilegivel]
    carimbo: float = float("inf")   # x a partir do qual começa a coluna do carimbo


def _num(t):
    t = re.sub(r"[^\d.]", "", t.replace(" ", "")).strip(".")
    try:
        return float(t)
    except ValueError:
        return None


SEM_PONTO = {63: 6.3, 125: 12.5, 42: 4.2}


def ler_quadro(folha):
    cab = {}
    posicoes = [p for p in folha.achar(r"^P0S(I|$)", folha.palavras) if p.cx > folha.largura * 0.6]
    if not posicoes:
        return None
    cab["pos"] = min(posicoes, key=lambda p: p.y0)
    # os demais rótulos estão no mesmo cabeçalho; cada escritório abrevia de um jeito
    for nome, padrao in (("tipo", r"^(TIP0|AC0$)"), ("bitola", r"^BIT"),
                         ("quant", r"^QUAN"), ("unit", r"^UNI"), ("total", r"^T0T")):
        achados = [p for p in folha.achar(padrao, folha.palavras)
                   if p.cx > folha.largura * 0.6 and -cab["pos"].h < p.cy - cab["pos"].cy < 2 * cab["pos"].h]
        if not achados:
            return None
        cab[nome] = min(achados, key=lambda p: p.y0)
    # no quadro com coluna "AÇO", os nomes dos grupos começam bem antes dela; no de coluna "TIPO" não,
    # e alargar ali invadiria a tabela vizinha
    x0 = cab["tipo"].x0 - (55 if chave(cab["tipo"].texto) == "AC0" else 15)
    x1 = cab["total"].x1 + 30
    centros = [cab[n].cx for n in ("tipo", "pos", "bitola", "quant", "unit", "total")]
    cortes = [(a + b) / 2 for a, b in zip(centros, centros[1:])]
    # bitola é alinhada à esquerda e quantidade à direita: corta na divisória das colunas
    cortes[1] = cab["bitola"].x0 - 4
    cortes[2] = cab["quant"].x0 - 4
    resumo_tit = [p for p in folha.achar(r"^RESUM0", folha.palavras)
                  if x0 < p.cx < x1 and p.y0 > cab["total"].y1]
    fim = min((p.y0 for p in resumo_tit), default=folha.altura) - 2

    grupos, ilegiveis, titulo = [], [], []
    for linha in folha.linhas(x0, cab["unit"].y1 + 4, x1, fim):
        cel = [""] * 6
        # divisórias curtas da tabela podem ser lidas como "1": são bem mais altas que o texto
        linha = [p for p in linha if p.h < 2 * cab["tipo"].h]
        if not linha:
            continue
        for p in linha:
            cel[sum(p.cx > c for c in cortes)] += p.texto.replace(" ", "")
        if not TIPO.match(cel[0]) and all(re.fullmatch(r"\d+(\.\d+)?", c) for c in cel[1:]):
            # cinco colunas numéricas são uma linha do quadro em que só o tipo do aço não foi lido
            bitola = SEM_PONTO.get(float(cel[2]), float(cel[2]))
            ilegiveis.append(Ilegivel(" ".join(cel).strip(), caixa(*linha), None, bitola if bitola in MASSA else None,
                                      int(float(cel[1])), None if titulo else len(grupos) or None))
            continue
        if TIPO.match(cel[0]):
            if titulo:
                texto = " ".join(p.texto for l in titulo for p in l)
                m = re.search(r"(?:\(|\s)\s*X\s*(\d[\d ]*)\)?[\sI1|]*$|(?<=\s)(\d+)\s*\)\s*$", texto)
                sem_numero = None if m else re.search(r"\(\s*X\s*\)?\s*$", texto)
                nome = texto[:m.start()] if m else texto[:sem_numero.start()] if sem_numero else texto
                grupos.append(Grupo(nome.strip(), int((m.group(1) or m.group(2)).replace(" ", "")) if m else 1,
                                    caixa=caixa(*[p for l in titulo for p in l]), mult_ilegivel=bool(sem_numero)))
                titulo = []
            v = [_num(c) for c in cel[1:]]
            # o ponto de '6.3' some na leitura dos traços: 63, 125 e 42 não são bitolas comerciais
            v[1] = SEM_PONTO.get(v[1], v[1])
            variavel = "VAR" in cel[4] and None not in (v[0], v[1], v[2], v[4])
            if grupos and variavel:
                grupos[-1].linhas.append(Linha(int(v[0]), cel[0], v[1], int(v[2]), None, int(v[4]), caixa(*linha)))
                continue
            if not grupos or any(x is None for x in v):
                ilegiveis.append(Ilegivel(" ".join(cel), caixa(*linha), cel[0], v[1] if v[1] in MASSA else None,
                                          None if v[0] is None else int(v[0]), len(grupos) or None))
                continue
            grupos[-1].linhas.append(Linha(int(v[0]), cel[0], v[1], int(v[2]), int(v[3]),
                                           int(v[4]), caixa(*linha)))
        elif (any(c.isalpha() for p in linha for c in p.texto)
              and not re.match(r"^(CM|MM|UND)+$", chave("".join(p.texto for p in linha)))):
            titulo.append(linha)

    resumo, pesos = {}, {}
    if resumo_tit:
        y = resumo_tit[0].y1
        for linha in folha.linhas(x0, y + 2, x1, y + 200):
            t = chave("".join(p.texto for p in linha))
            if t.startswith("PES0"):
                m = re.match(r"PES0T0TA.?((?:25|50|60)[AB])=?(\d+)", t)
                if m:
                    tipo = m.group(1)
                    pesos[tipo] = (float(m.group(2)), caixa(*linha))
                continue
            tokens = [p.texto.replace(" ", "") for p in linha]
            if tokens and TIPO.match(tokens[0]):
                v = [_num(t) for t in tokens[1:]]
                if v:
                    v[0] = SEM_PONTO.get(v[0], v[0])
                if len(v) == 3 and None not in v:
                    resumo[tokens[0], v[0]] = (v[1], v[2], caixa(*linha))
                else:
                    ilegiveis.append(Ilegivel(" ".join(tokens), caixa(*linha), tokens[0],
                                              v[0] if v and v[0] in MASSA else None, no_resumo=True))
    for k, g in enumerate(grupos, 1):
        g.ordem = k
    base = max((c[3] for _, _, c in resumo.values()), default=fim)
    return Quadro(x0, base, grupos, resumo, pesos, ilegiveis, folha.largura * 0.83)


def conferir_quadro(q):
    saida = []
    for i in q.ilegiveis:
        saida.append(Achado("Quadro de aço", NAO_VERIFICAVEL, "Linha não lida por completo", i.texto, i.caixa))
    linhas = [(g, l) for g in q.grupos for l in g.linhas]
    erros = 0
    for g, l in linhas:
        if l.unit is not None and l.quant * l.unit != l.total:
            erros += 1
            saida.append(Achado("Quadro de aço", DIVERGENTE, f"{g.rotulo} N{l.pos}: quantidade × unitário ≠ total",
                                f"{l.quant} × {l.unit} = {l.quant * l.unit} cm; quadro informa {l.total} cm", l.caixa))
        if g.mult > 1 and l.quant % g.mult:
            saida.append(Achado("Quadro de aço", DIVERGENTE, f"{g.rotulo} N{l.pos}: quantidade não divide pelas repetições",
                                f"{l.quant} barras para {g.mult} repetições", l.caixa))
    nomes = [chave(g.nome) for g in q.grupos]
    for i, g in enumerate(q.grupos):
        if nomes[i] in nomes[:i]:
            saida.append(Achado("Quadro de aço", DIVERGENTE, "Título de grupo repetido no quadro",
                                f"“{g.rotulo}” aparece mais de uma vez", g.caixa))
    if linhas and not erros:
        variaveis = sum(l.unit is None for _, l in linhas)
        saida.append(Achado("Quadro de aço", CONFORME, f"Multiplicações das {len(linhas) - variaveis} linhas do quadro",
                            f"{variaveis} linha(s) de comprimento variável (-VAR-): só o total entra na soma"
                            if variaveis else ""))
    return saida


def conferir_resumo(q, dados=None):
    """Se `dados` for informado, recebe as linhas da tabela quadro × resumo."""
    dados = {} if dados is None else dados
    linhas, pesos = dados.setdefault("aco", []), dados.setdefault("pesos", [])
    if not q.resumo:
        return [Achado("Resumo de aço", NAO_VERIFICAVEL, "Resumo de aço não localizado ou não lido")]
    saida, soma = [], {}
    for g in q.grupos:
        for l in g.linhas:
            soma[l.tipo, l.bitola] = soma.get((l.tipo, l.bitola), 0) + l.total / 100
    for chv in sorted(set(soma) | set(q.resumo)):
        nome = f"CA-{chv[0]} Ø{chv[1]:g}"
        if chv not in q.resumo:
            # a linha que falta pode ser a que não foi lida
            nao_lida = any(i.no_resumo and i.pode_ser(*chv) for i in q.ilegiveis)
            situacao = NAO_VERIFICAVEL if nao_lida else DIVERGENTE
            linhas.append({"aco": f"CA-{chv[0]}", "bitola": chv[1], "quadro_m": round(soma[chv], 1),
                           "resumo_m": None, "kg": None, "situacao": situacao})
            saida.append(Achado("Resumo de aço", situacao,
                                f"{nome}: linha do resumo não lida" if nao_lida else f"{nome} está no quadro e falta no resumo",
                                f"soma do quadro: {soma[chv]:.0f} m"))
            continue
        m, kg, cx = q.resumo[chv]
        calc = soma.get(chv, 0)
        erro, incerto = [], []
        if abs(calc - m) > 1:
            # linha do quadro não lida só pode fazer a soma dar a menos
            falta = calc < m and any(not i.no_resumo and i.pode_ser(*chv) for i in q.ilegiveis)
            (incerto if falta else erro).append(f"comprimento: quadro soma {calc:.0f} m, resumo informa {m:.0f} m"
                                                + (" (há linha do quadro não lida)" if falta else ""))
        massa = MASSA.get(chv[1])
        if massa is None:
            erro.append("bitola fora da NBR 7480")
        elif abs(m * massa - kg) > max(2, 0.03 * m * massa):
            erro.append(f"peso: {m:.0f} m × {massa} kg/m = {m * massa:.0f} kg, resumo informa {kg:.0f} kg")
        saida.append(Achado("Resumo de aço", DIVERGENTE if erro else NAO_VERIFICAVEL if incerto else CONFORME, nome,
                            "; ".join(erro + incerto) or f"{m:.0f} m, {kg:.0f} kg", cx))
        linhas.append({"aco": f"CA-{chv[0]}", "bitola": chv[1], "quadro_m": round(calc, 1), "resumo_m": m,
                       "kg": kg, "situacao": saida[-1].situacao})
    for tipo, (kg, cx) in q.pesos.items():
        calc = sum(v[1] for k, v in q.resumo.items() if k[0] == tipo)
        n = sum(k[0] == tipo for k in q.resumo)
        ok = abs(calc - kg) <= max(1, n)
        falta = calc < kg and any(i.no_resumo and i.tipo in (None, tipo) for i in q.ilegiveis)
        saida.append(Achado("Resumo de aço", CONFORME if ok else NAO_VERIFICAVEL if falta else DIVERGENTE, f"Peso total CA-{tipo}",
                            f"soma dos subtotais {calc:.0f} kg; informado {kg:.0f} kg"
                            + (" (há linha do resumo não lida)" if falta and not ok else ""), cx))
        pesos.append({"aco": f"CA-{tipo}", "soma_kg": calc, "informado_kg": kg, "situacao": saida[-1].situacao})
    for tipo in sorted({k[0] for k in q.resumo} - set(q.pesos)):
        saida.append(Achado("Resumo de aço", NAO_VERIFICAVEL, f"Peso total CA-{tipo} não lido"))
    return saida


# ---------------------------------------------------------------- desenho

CHAMADA = re.compile(r"(?<![\dX])(?:(\d+)X)?(\d+)N(\d+)[Ø0]?(5|63|8|10|125|16|20|25|32|(?<=Ø)42)(?:C/(?:\d+|NERV))?(?:C=(\d+|VAR))?(?![\d=])")
# outro padrão de escritório: posição antes da quantidade, 'N3 2x26 Ø 8 C=219'
CHAMADA_POS = re.compile(r"(?<![A-Z\d])N(\d+)\s+(?:(\d+)\s*[xX]\s*)?(\d+)\s*Ø\s*(\d+(?:\.\d)?)"
                         r"(?:\s+C/\s*(?:\d+|NERV))?(?:\s+C=\s*(\d+|VAR))?")


@dataclass
class Chamada:
    pos: int
    quant: int
    bitola: float
    comp: int
    frase: object
    duvidosa: bool = False   # há falha de leitura dentro do comprimento
    agrupada: bool = False   # '14 N4 N5 N10 C/10': só quantidade, sem bitola nem comprimento
    conta: str = ""          # como a quantidade está escrita: '10×20'

    @property
    def parcela(self):
        return self.conta or str(self.quant)


def _no_desenho(p, q):
    """À esquerda do quadro de aço, ou abaixo dele, onde o desenho pode avançar."""
    return p.x0 < q.x0 or (p.y0 > q.base + 30 and p.x0 < q.carimbo)


def _comp(t):
    return None if t == "VAR" else int(t)


def _bitola(t):
    return {"42": 4.2, "63": 6.3, "125": 12.5}.get(t) or float(t)


def chamadas(folha, q):
    """Chamadas de armadura com comprimento: '2x17 N4 ø6.3 C=37'."""
    fora = [f for f in folha.frases if _no_desenho(f, q)]
    # a barra de 'C/18' pode faltar na leitura dos traços
    comprimentos = [(f, re.match(r"^(?:C/?(?:\d+|NERV))?C=(\d+|VAR)", _k(f))) for f in fora]
    comprimentos = [(f, m.group(1)) for f, m in comprimentos if m]
    saida = []
    for f in fora:
        for m in CHAMADA_POS.finditer(f.texto):
            comp = m.group(5)
            if not comp and not f.texto[m.end():].strip():
                comp = _comprimento_abaixo(f, fora)
            if comp:
                saida.append(Chamada(int(m.group(1)), int(m.group(2) or 1) * int(m.group(3)),
                                     float(m.group(4)), _comp(comp), f,
                                     conta=f"{m.group(2)}×{m.group(3)}" if m.group(2) else ""))
    if saida:
        return saida
    for f in fora:
        k = _k(f)
        for m in CHAMADA.finditer(k):
            comp = m.group(5)
            if not comp:   # comprimento na linha de baixo
                perto = [(abs(c.cx - f.cx) + abs(c.y0 - f.y1), v) for c, v in comprimentos
                         if c.vertical == f.vertical and (
                             (abs(c.cx - f.cx) < 25 and abs(c.cy - f.cy) < 18) or _linha_seguinte(f, c))]
                comp = min(perto)[1] if perto else None
            if comp:
                saida.append(Chamada(int(m.group(3)), int(m.group(1) or 1) * int(m.group(2)),
                                     _bitola(m.group(4)), _comp(comp), f,
                                     bool(re.search(r"C=(\s+\d|\d+\s\d|\d+\.\d)", f.texto)),
                                     conta=f"{m.group(1)}×{m.group(2)}" if m.group(1) else ""))
    # escadas: várias posições numa chamada só, com a quantidade de cada uma e o espaçamento
    completas = {c.pos for c in saida}
    for f in fora:
        m = AGRUPADA.match(_k(f))
        if not m:
            continue
        for pos in map(int, re.findall(r"N(\d+)", m.group(2))):
            if pos not in completas:
                saida.append(Chamada(pos, int(m.group(1)), None, None, f, agrupada=True))
    return saida


AGRUPADA = re.compile(r"^(\d+)((?:N\d+){2,})C/\d+$")


NIVEL = re.compile(r"SUBSOLO\s*\d*|T[EÉ]RREO|COBERTA|MEZANINO|\d+\s*[º°O]?\s*PAV(?:TO|IMENTO)?|PAV(?:TO|IMENTO)\s*\d+",
                   re.I)


def _nivel(folha, f, raio=160.0):
    """Nome do pavimento escrito junto da chamada (elevação de pilar): o mais próximo, dentro do raio."""
    perto = [(math.hypot(n.cx - f.cx, n.cy - f.cy), m.group(0).upper())
             for n in folha.frases for m in [NIVEL.search(n.texto)] if m]
    perto = [p for p in perto if p[0] <= raio]
    if not perto:
        return None
    # '110PAVTO': o 'º' de '11ºPAVTO' lido como zero nos traços
    return re.sub(r"\s+", " ", re.sub(r"^(\d+)[0O]\s*(PAV)", r"\1º \2", min(perto)[1]))


def _soma(folha, cs):
    """'10×20 (junto a SUBSOLO 2) + 11×30 (junto a SUBSOLO 3) = 530': a conta da quantidade do desenho."""
    total = sum(c.quant for c in cs)
    if len(cs) == 1 and not cs[0].conta:
        return str(total)
    cs = sorted(cs, key=lambda c: -c.frase.cy)   # do pavimento de baixo para o de cima
    niveis = [_nivel(folha, c.frase) for c in cs]
    marca = len({n for n in niveis if n}) > 1   # o pavimento só ajuda se distingue as parcelas
    partes = [c.parcela + (f" (junto a {n})" if marca and n else "") for c, n in zip(cs, niveis)]
    return f"{' + '.join(partes)} = {total}"


def _linha_seguinte(f, c):
    """'C=112' na linha seguinte, alinhado pelo começo da chamada: com linhas de tamanhos diferentes,
    os centros se afastam. Em pé (de baixo para cima), o começo é a ponta de baixo e a linha seguinte
    fica à direita."""
    h, hc = (f.x1 - f.x0, c.x1 - c.x0) if f.vertical else (f.h, c.h)
    if not 0.6 <= hc / max(h, 0.1) <= 1.6:   # linhas da mesma chamada têm a mesma altura de letra
        return False
    if f.vertical:
        return abs(c.y1 - f.y1) <= 1.5 * h and 0 < c.x0 - f.x0 <= 2.5 * h
    return abs(c.x0 - f.x0) <= 1.5 * h and 0 < c.y0 - f.y0 <= 2.5 * h


def _comprimento_abaixo(f, frases):
    """'N10 48 Ø 8' com 'C/12 C=162' na linha seguinte (à direita, no texto vertical)."""
    h = (f.x1 - f.x0) if f.vertical else f.h
    candidatos = []
    for g in frases:
        if g is f or g.vertical != f.vertical:
            continue
        m = re.search(r"(?:^|\s)(?:C/\s*(?:\d+|NERV)\s+)?C=\s*(\d+|VAR)$", g.texto.strip())
        if not m:
            continue
        if f.vertical:   # avanço do texto = y para cima; linha seguinte = x maior
            ao_lado = g.x1 > f.x1 and g.x0 >= f.x0 - 1 and g.x1 - f.x1 < 2.5 * h
            cruza = min(f.y1, g.y1) - max(f.y0, g.y0) > 0
            dist = g.x0 - f.x0
        else:
            ao_lado = g.y1 > f.y1 and g.y0 >= f.y0 - 1 and g.y1 - f.y1 < 2.5 * h
            cruza = min(f.x1, g.x1) - max(f.x0, g.x0) > 0
            dist = g.y0 - f.y0
        if ao_lado and cruza:
            candidatos.append((dist, m.group(1)))
    return min(candidatos)[1] if candidatos else None


def _k(f):
    # mantém o ponto das bitolas fora da expressão: 6.3 -> 63, 12.5 -> 125.
    # '7 17 N4 Ø 5': o 'x' miúdo de '7x17' não foi lido; dois números antes da posição só podem ser
    # repetições × quantidade
    return chave(re.sub(r"^(\d+) (\d+) (N\d)", r"\1X\2 \3", f.texto.strip()))


def _sem_prefixo(k):
    # o 'A' de 'ARM. PUNÇÃO' às vezes não é reconhecido nos traços: 'RM PUNÇO'
    return re.sub(r"^(?:A?RM)?PUNC[A0]*", "", k.replace("-", ""))


ELEMENTO = re.compile(r"^(?:[PVLBS][1-9]|DETE|DETF|FRETAGEM\d|P0SICI0NAMENT0)")


def _empilhar(frases):
    """Une títulos quebrados em várias linhas ('P105=P106=' / 'P108=P113')."""
    frases = sorted(frases, key=lambda f: f.y0)
    # "ARM.PUNÇÃO -" é plotado à parte: o título começa nele
    prefixos = [f for f in frases if "PUNC" in chave(f.texto) and "=" not in f.texto]
    for n, f in enumerate(frases):
        for a in prefixos:
            if a is not f and abs(a.y1 - f.y1) < 0.4 * f.h and 0 <= f.x0 - a.x1 < 5 * f.h:
                frases[n] = Palavra(a.texto + " " + f.texto, a.x0, f.y0, f.x1, f.y1)
    frases = [f for f in frases if f not in prefixos]
    usado, saida = set(), []
    for i, f in enumerate(frases):
        if i in usado:
            continue
        while chave(f.texto).endswith("="):
            for j in range(i + 1, len(frases)):
                g = frases[j]
                if j not in usado and abs(g.x0 - f.x0) < 2 * g.h and -2 < g.y0 - f.y1 < 1.5 * g.h:
                    usado.add(j)
                    f = Palavra(f.texto + g.texto, f.x0, f.y0, max(f.x1, g.x1), g.y1)
                    break
            else:
                break
        saida.append(f)
    return saida


def _titulos(folha, q, minimo):
    """Títulos de elementos do desenho e os grupos do quadro que apontam para cada um."""
    grandes = unir([p for p in folha.palavras
                    if not p.vertical and _no_desenho(p, q) and p.h >= minimo], vao=1.6)
    grandes = [(f, _sem_prefixo(chave(f.texto))) for f in _empilhar(grandes)]
    titulos = [(f, k) for f, k in grandes if ELEMENTO.match(k)]
    grupos = {}
    for i, g in enumerate(q.grupos):
        nome = _sem_prefixo(chave(g.nome))
        # sem espaços, 'V1 14X100' começa com 'V11': o nome tem de acabar onde acaba a palavra
        primeira = [_sem_prefixo(chave(f.texto.split()[0])) if f.texto.split() else "" for f, _ in titulos]
        iguais = [j for j, (_, k) in enumerate(titulos)
                  if k.startswith(nome) and (len(k) == len(nome) or not nome[-1:].isdigit()
                                             or not k[len(nome)].isdigit() or primeira[j] == nome)]
        exatos = [j for j in iguais if primeira[j] == nome]
        iguais = exatos or iguais
        if not iguais:
            # o 'V' de 'VERTICAIS' e o 'H' de 'HORIZONTAIS' às vezes não são reconhecidos nos traços
            primeiro = re.split(r"=|H?0RIZ|V?ERTIC|\(", nome)[0]
            tipo = re.search(r"\(TIP0\w\)", nome)
            r = re.compile(r"(?<![=A-Z])" + re.escape(primeiro) + r"(?=$|=|\d{2}X\d|\(|ATENTAR|H|0RIZ)")
            iguais = [j for j, (_, k) in enumerate(titulos)
                      if r.search(k) and (not tipo or tipo.group() in k)]
        if iguais:
            grupos.setdefault(max(iguais, key=lambda j: titulos[j][0].h), []).append(i)
    # rótulos miúdos de planta ('B317') não são títulos de detalhe: não disputam chamadas
    if grupos:
        altura = 0.8 * sorted(titulos[j][0].h for j in grupos)[len(grupos) // 2]
        manter = [j for j, (t, _) in enumerate(titulos) if j in grupos or t.h >= altura]
        grupos = {manter.index(j): v for j, v in grupos.items()}
        titulos = [titulos[j] for j in manter]
    return [t for t, _ in titulos], grupos


def _acertos(grupo, chamadas_do_titulo):
    """Quantas posições do grupo têm comprimento e bitola iguais aos do desenho."""
    vistas = {(c.pos, c.bitola, c.comp) for c in chamadas_do_titulo}
    return sum((l.pos, l.bitola, l.unit) in vistas for l in grupo.linhas)


def _distribuir(folha, q):
    """(chamadas por grupo, avisos sobre títulos) — um título vale para um grupo só."""
    ch = chamadas(folha, q)
    if len(q.grupos) == 1:
        # planta inteira de laje ou escada: o título fica embaixo do desenho e L1, L2 são nomes de laje
        nome = chave(q.grupos[0].nome)
        g = q.grupos[0]
        # o nome pode vir ilegível (minúsculas plotadas em traços): basta o desenho trazer a maior parte das posições
        if ((len(nome) > 12 and any(nome in chave(f.texto) for f in folha.frases if _no_desenho(f, q)))
                or (len(g.linhas) >= 8 and _acertos(g, ch) >= 0.75 * len(g.linhas))):
            return ch, {0: list(ch)}, []
    alturas = sorted(c.frase.h if not c.frase.vertical else c.frase.x1 - c.frase.x0 for c in ch)
    titulos, grupos = _titulos(folha, q, 1.4 * alturas[len(alturas) // 2])
    por_titulo = {}
    for c in ch:
        acima = [(j, t) for j, t in enumerate(titulos) if t.y0 <= c.frase.cy and t.x0 <= c.frase.cx + 60]
        # um título de fileira mais baixa, entre o candidato e a chamada, encerra o detalhe do candidato
        acima = [(j, t) for j, t in acima
                 if not any(u.y0 > t.y1 + t.h and u.y1 <= c.frase.cy for _, u in acima)]
        cand = [(3 * max(0, c.frase.cy - t.y1) + 3 * max(0, t.x0 - c.frase.cx) + 0.6 * max(0, c.frase.cx - t.x0), j)
                for j, t in acima]
        if cand:
            por_titulo.setdefault(min(cand)[1], []).append(c)
    dono, sobras, avisos = {}, [], []
    for j, lista in grupos.items():
        lista = sorted(lista, key=lambda i: -_acertos(q.grupos[i], por_titulo.get(j, [])))
        dono[lista[0]] = j
        sobras += lista[1:]
    livres = [j for j in por_titulo if j not in grupos]
    sem_titulo = [i for i in range(len(q.grupos)) if i not in dono and i not in sobras]
    for i in sem_titulo:   # detalhe com outro nome ('GRAMPOS' desenhado em 'curvas horizontais')
        g = q.grupos[i]
        iguais = [j for j in livres if g.linhas and _acertos(g, por_titulo[j]) == len(g.linhas)]
        if len(iguais) == 1:
            dono[i] = iguais[0]
            livres.remove(iguais[0])
    for i in sorted(sobras):
        g = q.grupos[i]
        melhor = max(livres, key=lambda j: _acertos(g, por_titulo[j]), default=None)
        if melhor is not None and _acertos(g, por_titulo[melhor]) >= 0.75 * len(g.linhas):
            dono[i] = melhor
            livres.remove(melhor)
            avisos.append(Achado("Quadro de aço", DIVERGENTE, f"Título errado no quadro: “{g.rotulo}”",
                                 f"os dados desse grupo correspondem ao detalhe “{titulos[melhor].texto.lstrip('-| ')}”", g.caixa))
    por_grupo = {i: list(por_titulo.get(j, [])) for i, j in dono.items()}
    for i, j in dono.items():
        q.grupos[i].titulo_desenho = titulos[j]
    _realocar(q, por_grupo)
    sobrou = _pelo_conteudo(q, ch, por_grupo)
    for j in livres:
        # nome de laje ('L4' com 'h=12' embaixo) ou título cujas chamadas acharam dono pelo conteúdo
        if _nome_de_laje(folha, titulos[j]) or not any(c in sobrou for c in por_titulo[j]):
            continue
        avisos.append(Achado("Desenho × quadro", DIVERGENTE, "Detalhe do desenho sem grupo no quadro de aço",
                             f"“{titulos[j].texto.lstrip('-| ')}” tem chamadas de armadura e não aparece no quadro",
                             caixa(titulos[j])))
    return ch, por_grupo, avisos


def _nome_de_laje(folha, t):
    if not re.fullmatch(r"L\d+[A-Z]?", chave(t.texto)):
        return False
    return any(re.match(r"H=\d", chave(p.texto)) and 0 <= p.y0 - t.y1 < 1.5 * t.h and abs(p.x0 - t.x0) < 2 * t.h
               for p in folha.palavras)


def _pelo_conteudo(q, ch, por_grupo):
    """Chamadas sem dono, ou que não casam com nada do seu grupo, vão para o único grupo que tem
    a mesma posição, bitola e comprimento — títulos centrados no painel ou lidos com falha.
    Devolve as chamadas que continuaram sem dono."""
    com_titulo = set(por_grupo)
    linhas = {i: {(l.pos, l.bitola, l.unit) for l in g.linhas} for i, g in enumerate(q.grupos)}
    dono = {id(c): i for i, lista in por_grupo.items() for c in lista}
    sobrou = []
    for c in ch:
        k = (c.pos, c.bitola, c.comp)
        atual = dono.get(id(c))
        if atual is not None and k in linhas[atual]:
            continue
        destinos = [i for i in linhas if k in linhas[i] and i != atual]
        if len(destinos) != 1:
            if atual is None:
                sobrou.append(c)
            continue
        if atual is not None:
            por_grupo[atual].remove(c)
        por_grupo.setdefault(destinos[0], []).append(c)
    # grupo sem título só conta como localizado se o desenho trouxer a maior parte das posições
    for i in [i for i in por_grupo if i not in com_titulo]:
        if _acertos(q.grupos[i], por_grupo[i]) < 0.5 * len(q.grupos[i].linhas):
            sobrou += por_grupo.pop(i)
    return sobrou


def _citada(folha, pos, chamadas_do_grupo, q=None):
    """Se 'N<pos>' aparece em algum texto da região do detalhe, mesmo sem chamada completa.
    Com um grupo só no quadro, a região é o desenho todo: na laje a barra é marcada só com 'N34', e as
    poucas chamadas completas não dizem onde fica o detalhe."""
    fr = [c.frase for c in chamadas_do_grupo]
    x0, y0 = min(f.x0 for f in fr) - 40, min(f.y0 for f in fr) - 40
    x1, y1 = max(f.x1 for f in fr) + 40, max(f.y1 for f in fr) + 40
    todo = q is not None and len(q.grupos) == 1
    r = re.compile(rf"(?<![A-Z\d])N\s*{pos}(?!\d)")
    return any((_no_desenho(p, q) if todo else x0 <= p.cx <= x1 and y0 <= p.cy <= y1)
               and r.search(p.texto.upper()) for p in folha.palavras + folha.frases)


def _pedaco_nao_lido(folha, l, chamadas_do_grupo, todas):
    """Texto com 'N<pos>' — ou com a bitola e o comprimento da posição — na região do detalhe
    que não virou chamada completa."""
    pos = l.pos
    fr = [c.frase for c in chamadas_do_grupo]
    x0, y0 = min(f.x0 for f in fr) - 40, min(f.y0 for f in fr) - 40
    x1, y1 = max(f.x1 for f in fr) + 40, max(f.y1 for f in fr) + 40
    usadas = {id(c.frase) for c in todas}
    r = re.compile(rf"(?<![A-Z\d])N\s*{pos}(?!\d)")
    resto = re.compile(rf"^Ø\s*{re.escape(f'{l.bitola:g}')}\s+C=\s*{l.unit}$") if l.unit else None
    for p in folha.frases:
        if id(p) not in usadas and x0 <= p.cx <= x1 and y0 <= p.cy <= y1 and (
                r.search(p.texto.upper()) or (resto and resto.match(p.texto.strip()))):
            return p
    return None


def _agrupadas_pelo_conteudo(q, ch, por_grupo):
    """Chamada agrupada sem dono vai para o único grupo que tem todas as posições que ela cita."""
    com_dono = {id(c) for lista in por_grupo.values() for c in lista}
    for c in ch:
        if not c.agrupada or id(c) in com_dono:
            continue
        citadas = set(map(int, re.findall(r"N(\d+)", _k(c.frase))))
        destinos = [i for i, g in enumerate(q.grupos) if citadas <= {l.pos for l in g.linhas}]
        if len(destinos) == 1:
            por_grupo.setdefault(destinos[0], []).append(c)


def _realocar(q, por_grupo):
    """Detalhes à parte ('Det. F601') podem ficar mais perto do título vizinho.

    Uma chamada que não existe no grupo onde caiu muda para o único grupo que a
    espera com a mesma posição, bitola e comprimento e ainda não a recebeu.
    """
    for i, lista in list(por_grupo.items()):
        proprias = {l.pos for l in q.grupos[i].linhas}
        for c in [c for c in lista if c.pos not in proprias]:
            destinos = [j for j, outra in por_grupo.items()
                        if any((l.pos, l.bitola, l.unit) == (c.pos, c.bitola, c.comp) for l in q.grupos[j].linhas)
                        and c.pos not in {x.pos for x in outra}]
            if len(destinos) == 1:
                lista.remove(c)
                por_grupo[destinos[0]].append(c)


REPETICOES = re.compile(r"R?E?PETI\w*\W*(?:TOTAIS\W*)?\(\s*(\d+)\s*X\s*\)", re.I)


def repeticoes_no_desenho(folha, t):
    """'REPETIÇÕES:(3x)' logo abaixo do título do detalhe."""
    if t is None:
        return None
    for f in folha.frases:
        m = REPETICOES.search(f.texto)
        if m and -t.h < f.y0 - t.y0 < 3 * t.h and abs(f.x0 - t.x0) < 6 * t.h:
            return int(m.group(1))
    m = REPETICOES.search(t.texto)
    return int(m.group(1)) if m else None


def conferir_desenho(folha, q, dados=None):
    """Confronta cada posição do quadro com as chamadas do detalhe correspondente."""
    if not chamadas(folha, q):
        return [Achado("Desenho × quadro", NAO_VERIFICAVEL, "Nenhuma chamada de armadura lida no desenho")]
    ch_todas, por_grupo, saida = _distribuir(folha, q)
    _agrupadas_pelo_conteudo(q, ch_todas, por_grupo)
    certos = so_quant = 0
    pela_media = []
    for i, g in enumerate(q.grupos):
        if i not in por_grupo:
            saida.append(Achado("Desenho × quadro", NAO_VERIFICAVEL, f"Sem título no desenho para “{g.rotulo}”",
                                "grupo do quadro não localizado em prancha", g.caixa))
            continue
        rep = repeticoes_no_desenho(folha, g.titulo_desenho)
        mult = g.mult
        # o multiplicador do quadro pode somar pavimentos ('(4x)' no detalhe, 'X64' no quadro): ele prevalece
        if rep and g.mult == 1:
            mult = rep   # o quadro não diz (ou o número não foi lido): vale o título do desenho
        elif g.mult_ilegivel:
            saida.append(Achado("Desenho × quadro", NAO_VERIFICAVEL, f"{g.rotulo}: número de repetições não lido",
                                "o título do quadro traz “(X…)” sem número legível e o desenho não o informa", g.caixa))
            continue
        desenho = {}
        for c in por_grupo[i]:
            desenho.setdefault(c.pos, []).append(c)
        # onde fica o detalhe do grupo: o título e as chamadas que caíram nele
        partes = [f for f in [g.titulo_desenho] + [c.frase for c in por_grupo[i]] if f is not None]
        no_desenho = dict(outra_caixa=caixa(*partes) if partes else None,
                          outra_legenda=f"Detalhe “{g.titulo_desenho.texto.lstrip('-| ') if g.titulo_desenho else g.rotulo}” no desenho")
        no_quadro = dict(outra_caixa=g.caixa, outra_legenda=f"“{g.rotulo}” no quadro de aço")
        for l in g.linhas:
            item = f"{g.rotulo} N{l.pos}"
            cs = desenho.pop(l.pos, None)
            if not cs:
                if folha.com_texto and por_grupo[i] and not _citada(folha, l.pos, por_grupo[i], q):
                    saida.append(Achado("Desenho × quadro", DIVERGENTE, f"{item} está no quadro e falta no desenho",
                                        f"{l.quant} Ø{l.bitola:g} C={'VAR' if l.unit is None else l.unit} no quadro; N{l.pos} não aparece no detalhe",
                                        l.caixa, **no_desenho))
                else:
                    saida.append(Achado("Desenho × quadro", NAO_VERIFICAVEL, item,
                                        "chamada com comprimento não encontrada no desenho", l.caixa, **no_desenho))
                continue
            if any(c.duvidosa for c in cs):
                saida.append(Achado("Desenho × quadro", NAO_VERIFICAVEL, item,
                                    f"comprimento lido com falha no desenho: “{next(c for c in cs if c.duvidosa).frase.texto}”",
                                    caixa(*[c.frase for c in cs])))
                continue
            erro, media = [], False
            if all(c.agrupada for c in cs):
                qd = sum(c.quant for c in cs)
                if qd * mult == l.quant:
                    so_quant += 1
                else:
                    vezes = f" × {mult} repetições = {qd * mult}" if mult > 1 else ""
                    saida.append(Achado("Desenho × quadro", DIVERGENTE, item,
                                        f"quantidade no desenho {qd}{vezes}, no quadro {l.quant} (chamada agrupada: “{cs[0].frase.texto}”)",
                                        caixa(*[c.frase for c in cs]), l.caixa, f"N{l.pos} no quadro de aço"))
                continue
            bit = sorted({c.bitola for c in cs})
            if bit != [l.bitola]:
                erro.append(f"bitola no desenho {'/'.join(f'{b:g}' for b in bit)}, no quadro {l.bitola:g}")
            comp = sorted({c.comp for c in cs}, key=lambda v: -1 if v is None else v)
            texto_comp = "/".join("VAR" if v is None else str(v) for v in comp)
            if l.unit is None or None in comp:
                if comp != [l.unit]:
                    erro.append(f"comprimento no desenho {texto_comp}, no quadro {'VAR' if l.unit is None else l.unit}")
            elif comp != [l.unit]:
                # trechos de comprimentos diferentes: o quadro traz a média, arredondada
                media = (len(comp) > 1 and
                         abs(sum(c.comp * c.quant for c in cs) / sum(c.quant for c in cs) - l.unit) <= 1)
                if not media:
                    erro.append(f"comprimento no desenho {texto_comp} cm, no quadro {l.unit} cm")
            qd = sum(c.quant for c in cs)
            if qd * mult != l.quant:
                vezes = f" × {mult} repetições = {qd * mult}" if mult > 1 else ""
                erro.append(f"quantidade no desenho {_soma(folha, cs)}{vezes}, no quadro {l.quant}")
            pedaco = None
            if erro and len(erro) == 1 and qd * mult < l.quant and not folha.com_texto:
                pedaco = _pedaco_nao_lido(folha, l, por_grupo[i], ch_todas)
            if pedaco:
                # leitura dos traços: a chamada que falta está ali, só não foi lida inteira
                saida.append(Achado("Desenho × quadro", NAO_VERIFICAVEL, item,
                                    f"{erro[0]}; há chamada de N{l.pos} lida só em parte: “{pedaco.texto}”",
                                    caixa(pedaco)))
            elif erro:
                saida.append(Achado("Desenho × quadro", DIVERGENTE, item, "; ".join(erro),
                                    caixa(*[c.frase for c in cs]), l.caixa, f"N{l.pos} no quadro de aço"))
            else:
                certos += 1
                if media:
                    pela_media.append(f"{item} ({texto_comp} cm no desenho, {l.unit} cm no quadro)")
        for pos, cs in desenho.items():
            if all(c.agrupada for c in cs):
                continue   # chamada agrupada sem bitola: não basta para dizer que a posição falta no quadro
            nao_lida = next((x for x in q.ilegiveis if not x.no_resumo and x.grupo in (None, g.ordem)
                             and x.pos in (None, pos)), None)
            if nao_lida:
                saida.append(Achado("Desenho × quadro", NAO_VERIFICAVEL, f"{g.rotulo} N{pos}: linha do quadro não lida",
                                    f"{cs[0].frase.texto}; no quadro: “{nao_lida.texto}”", caixa(cs[0].frase),
                                    nao_lida.caixa, f"N{pos} no quadro de aço"))
                continue
            saida.append(Achado("Desenho × quadro", DIVERGENTE, f"{g.rotulo} N{pos} está no desenho e falta no quadro",
                                cs[0].frase.texto, caixa(cs[0].frase), **no_quadro))
    if dados is not None:
        dados["armadura"] = {"certas": certos, "total": sum(len(g.linhas) for g in q.grupos)}
    if certos:
        saida.append(Achado("Desenho × quadro", CONFORME, f"{certos} posições conferem em bitola, quantidade e comprimento",
                            "pelo comprimento médio dos trechos: " + "; ".join(pela_media) if pela_media else ""))
    if so_quant:
        saida.append(Achado("Desenho × quadro", CONFORME, f"{so_quant} posições conferem só em quantidade",
                            "chamadas agrupadas ('14 N4 N5 N10 C/10') não indicam bitola nem comprimento"))
    return saida
