"""Presença das informações obrigatórias e coerência de carimbo e revisões."""
import re

from .achados import AUSENTE, CONFORME, DIVERGENTE, NAO_VERIFICAVEL, Achado, caixa
from .folha import chave

G = "Documentação"
TIPOS = (("FORMA", "fôrma"), ("FOR_", "fôrma"), ("PRT", "protensão"), ("PRO_", "protensão"), ("ARM", "armação"), ("VIGA", "armação"), ("VIG", "armação"),
         ("LAJ", "armação"), ("ESC_", "armação"), ("ESCADA", "armação"), ("FUND", "fundação"), ("LOC", "locação"))

CARIMBO = (("Cliente", "CLIENTE|REALIZA.A0"), ("Obra", None), ("Responsável técnico", "RESP0NS.{0,2}V"),
           ("Registro profissional (RNP/CREA)", None), ("Projetista", "PR0JETISTA"),
           ("Escala", "ESCA[LI]A"), ("Data de emissão inicial", "EMISSA0INI?CIAL"),
           ("Data da revisão", "DATA"), ("Assunto", "ASSUNT0|C0NTE.D0"),
           ("Folha", "F0LHA|PRAN?CHA"),
           ("Quadro de revisões (descrição)", "DESCRI.A0"))
# informações gerais: basta estarem em uma prancha do conjunto
GERAIS = (("Resistência do concreto (fck)", "FCK(?!J)|CLASSEDEC0NCRET0"),   # 'fckj' é a da protensão
          ("Relação água-cimento", "GUA[-/]?CIMENT0"),
          ("Classe de agressividade ambiental", "AGRESSIVIDADE"),
          ("Módulo de elasticidade", "ELASTICIDADE"),
          ("Lista de normas técnicas de referência", "N0RMAST.{0,2}CNICAS"),
          ("Cobrimentos nominais", "C0BRIMENT0"),
          ("Diâmetro dos pinos de dobramento", "PIN0SDED0BRAMENT0"),
          ("Cargas adotadas", "CARREGAMENT0|CARGAS"),
          ("Legenda dos pilares", "(LEGENDAD0S|C0NVEN.A0DE)PILARES"),
          ("Notas / observações gerais", "N0TAS|0BSERVA.0ES"),
          ("Contraflechas", "C0NTRAFLECHA"),
          ("Força de protensão", "F0R.A(INICIAL)?DEPR0TENSA0"),
          ("Especificação da cordoalha", "CP190"),
          ("Legenda das ancoragens", "LEGENDADASANC0RAGENS"))
# quantitativos: cada prancha precisa trazer os seus
POR_TIPO = {
    "armação": (("Quadro de aço", "P0SI.A0|A.0P0SBIT"), ("Resumo de aço", "RESUM0(DE)?A.0")),
    "protensão": (("Quadro de cabos", "PR0TENSA0:*A.0|CAB0.{0,12}C0MPRIMENT0"),
                  ("Resumo de protensão", "RESUM0DEPR0TENSA0")),
}


def gerais_presentes(folha):
    return [item for item, padrao in GERAIS if re.search(padrao, folha.tudo)]


def tipo_da_prancha(nome, folha=None):
    """Pelo nome do arquivo; se ele não disser ('PIL', '28P'), pelo campo de conteúdo do carimbo."""
    n = nome.upper()
    tipo = next((t for marca, t in TIPOS if marca in n), None)
    if folha is None:
        return tipo
    if tipo == "protensão":
        # fretagem das ancoragens fica na série de protensão (PRT), mas é prancha de armadura
        conteudo = conteudo_do_carimbo(folha)
        if "FRETAG" in conteudo and not re.search(POR_TIPO["protensão"][0][1], folha.tudo):
            return "armação"
    return tipo or _tipo_pelo_carimbo(folha)


def conteudo_do_carimbo(folha):
    """Texto abaixo do rótulo CONTEÚDO/ASSUNTO do carimbo, em chave."""
    if getattr(folha, "_conteudo", None) is not None:
        return folha._conteudo
    rotulos = [p for p in folha.frases if p.x0 > folha.largura * 0.75
               and re.fullmatch(r"C0NTE.D0|ASSUNT0:*", chave(p.texto))]
    textos = []
    for r in rotulos:
        abaixo = [p for p in folha.frases if 0 < p.y0 - r.y1 < 45 and r.x0 - 10 < p.x0 < r.x0 + 0.2 * folha.largura]
        textos.append(chave(" ".join(p.texto for p in sorted(abaixo, key=lambda p: (p.y0, p.x0)))))
    folha._conteudo = " ".join(textos)
    return folha._conteudo


def _tipo_pelo_carimbo(folha):
    for texto in [conteudo_do_carimbo(folha)]:
        if "PR0TENS" in texto:
            return "protensão"
        if "F0RMA" in texto:
            return "fôrma"
        if re.search(r"ARM|DETALHAMENT0", texto):
            return "armação"
    return None


def _no_carimbo(folha):
    return [p for p in folha.palavras if p.x0 > folha.largura * 0.8]


def valores_de_projeto(folha):
    """fck, a/c, CAA e Eci, lidos dos valores grandes acima do carimbo."""
    for f in folha.frases:
        m = re.search(r"(?<!\d)(\d\d)(0\d\d)(IV|I{1,3})(\d\d)(?!\d)", chave(f.texto))
        if m:
            return {"fck (MPa)": m.group(1), "a/c": "0." + m.group(2)[1:],
                    "CAA": m.group(3), "Eci (GPa)": m.group(4)}
    return {}


def _revisao(folha):
    saida = []
    no_nome = re.search(r"-(R\d\d)(?![\dA-Z])", folha.nome.upper()) if folha.pagina == 1 else None
    carimbo = _no_carimbo(folha)
    linhas = {}
    # há quadros que numeram a revisão como 'R01' e outros só como '01', sob o rótulo 'REV.'
    rev = next((p for p in carimbo if chave(p.texto) == "REV"), None)
    for p in carimbo:
        t = p.texto.replace(" ", "").replace("O", "0")
        if rev and abs(p.cx - rev.cx) < 25 and p.y0 > rev.y1 and re.fullmatch(r"\d\d", t):
            t = "R" + t
        m = re.fullmatch(r"R\d\d", t)
        if not m:
            continue
        na_linha = " ".join(q.texto.replace(" ", "") for q in carimbo if abs(q.cy - p.cy) < 0.6 * p.h)
        data = re.search(r"\d\d/\d\d/\d{4}", na_linha)
        if data:
            linhas[m.group()] = (data.group(), p)
    if not linhas:
        return [Achado(G, NAO_VERIFICAVEL, "Quadro de revisões não lido")]
    ultima = max(linhas)
    data, palavra = linhas[ultima]
    if no_nome:
        ok = no_nome.group(1) == ultima
        saida.append(Achado(G, CONFORME if ok else DIVERGENTE, "Revisão do arquivo × quadro de revisões",
                            f"arquivo {no_nome.group(1)}, última linha {ultima}", caixa(palavra)))
    ordem = [tuple(reversed(linhas[r][0].split("/"))) for r in sorted(linhas)]
    if ordem != sorted(ordem):
        saida.append(Achado(G, DIVERGENTE, "Datas das revisões fora de ordem",
                            ", ".join(f"{r} {linhas[r][0]}" for r in sorted(linhas)), caixa(palavra)))
    faltam = [f"R{i:02d}" for i in range(int(ultima[1:])) if f"R{i:02d}" not in linhas]
    if faltam:
        saida.append(Achado(G, NAO_VERIFICAVEL, "Revisões anteriores não encontradas", ", ".join(faltam)))
    if rev:
        for p in carimbo:
            if "INCIAL" in chave(p.texto):
                saida.append(Achado(G, DIVERGENTE, "Erro de digitação no quadro de revisões",
                                    "escrito “INCIAL” em vez de “INICIAL”", caixa(p)))
    if any(chave(p.texto) in ("PRACHA", "N°PRACHA") for p in carimbo):
        p = next(p for p in carimbo if chave(p.texto).endswith("PRACHA"))
        saida.append(Achado(G, DIVERGENTE, "Erro de digitação no carimbo",
                            "escrito “PRACHA” em vez de “PRANCHA”", caixa(p)))
    rotulo = next((f for f in folha.frases if "DATADAREVISA0" in chave(f.texto)), None)
    if rotulo:
        datas = [(p.y0 - rotulo.y0, p) for p in carimbo
                 if 0 < p.y0 - rotulo.y0 < 30 and abs(p.x0 - rotulo.x0) < 80
                 and re.fullmatch(r"\d\d/\d\d/\d{4}", p.texto.replace(" ", ""))]
        if datas:
            p = min(datas, key=lambda d: d[0])[1]
            lida = p.texto.replace(" ", "")
            saida.append(Achado(G, CONFORME if lida == data else DIVERGENTE,
                                "Data da revisão no carimbo × quadro de revisões",
                                f"carimbo {lida}, {ultima} {data}", caixa(p)))
        else:
            saida.append(Achado(G, AUSENTE, "Data da revisão não preenchida no carimbo", "", caixa(rotulo)))
    return saida


def edicoes_de_normas(folha):
    """{número da NBR: {ano: frase}} citadas na folha."""
    anos = {}
    for f in folha.frases:
        for m in re.finditer(r"NBR(\d{4,5}?):*((?:19|20)\d\d)(?!\d)", chave(f.texto)):
            anos.setdefault(m.group(1), {}).setdefault(m.group(2), f)
    return anos


def so_detalhes(folha):
    """Protensão apenas com detalhes genéricos: sem resumo e sem cabos identificados em planta."""
    return (tipo_da_prancha(folha.nome, folha) == "protensão" and "DETALHEGENERIC0" in folha.tudo
            and "RESUM0DE" not in folha.tudo
            and not any(re.fullmatch(r"C\d+", f.texto.strip()) for f in folha.frases))


def tem_telas(folha):
    return bool(re.search(r"RELA.A0DASTELAS|RESUM0DASTELAS", folha.tudo))


def conferir(folha):
    saida = []
    tipo = tipo_da_prancha(folha.nome, folha)
    exigidos = list(CARIMBO) + list(POR_TIPO.get(tipo, ()))
    if tipo is None:
        saida.append(Achado(G, NAO_VERIFICAVEL, "Tipo de prancha não identificado pelo nome do arquivo nem pelo carimbo",
                            "só foram conferidos os itens comuns"))
    presentes = []
    if so_detalhes(folha):   # prancha de detalhes típicos não tem cabos para quantificar
        exigidos = [(i, p) for i, p in exigidos if i not in ("Quadro de cabos", "Resumo de protensão")]
    if tem_telas(folha):   # tela soldada tem relação e resumo próprios, sem quadro de barras
        exigidos = [(i, p) for i, p in exigidos if i not in ("Quadro de aço", "Resumo de aço")]
        saida.append(Achado(G, NAO_VERIFICAVEL, "Relação de telas soldadas",
                            "o app não confere telas soldadas com o desenho: conferir à mão"))
    for item, padrao in exigidos:
        # "OBRA" sozinho é rótulo de carimbo; dentro de frase não conta
        if item.startswith("Registro profissional"):   # palavra inteira: "RECREATIVA" não é CREA
            achou = any(re.search(r"\b(RNP|CREA)\b", f.texto.upper()) for f in folha.frases)
        elif padrao:
            achou = re.search(padrao, folha.tudo)
        else:
            achou = folha.achar(r"^0BRA:*$") or re.search("EMPREENDIMENT0", folha.tudo)
        if achou:
            presentes.append(item)
        else:
            saida.append(Achado(G, AUSENTE, item, f"não localizado na prancha de {tipo or 'tipo desconhecido'}"))
    if presentes:
        saida.append(Achado(G, CONFORME, f"{len(presentes)} itens obrigatórios presentes", ", ".join(presentes)))

    anos = edicoes_de_normas(folha)
    for norma, por_ano in sorted(anos.items()):
        if len(por_ano) > 1:
            saida.append(Achado(G, DIVERGENTE, f"NBR {norma} citada com edições diferentes",
                                " e ".join(sorted(por_ano)), caixa(*list(por_ano.values())[:1])))

    numero = re.match(r"(?:.*?[-_])??(\d{3})-", folha.nome)
    if numero and folha.pagina == 1:
        grandes = [p for p in _no_carimbo(folha) if p.h > 10 and p.cy > folha.altura * 0.9
                   and re.fullmatch(r"0?\d{3}", p.texto.replace(" ", ""))]
        if grandes:
            lido = grandes[-1].texto.replace(" ", "")
            saida.append(Achado(G, CONFORME if int(lido) == int(numero.group(1)) else DIVERGENTE,
                                "Número da folha × nome do arquivo",
                                f"carimbo {lido}, arquivo {numero.group(1)}", caixa(grandes[-1])))
    return saida + _revisao(folha)
