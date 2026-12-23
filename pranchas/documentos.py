"""Presença das informações obrigatórias e coerência de carimbo e revisões."""
import re

from .achados import AUSENTE, CONFORME, DIVERGENTE, NAO_VERIFICAVEL, Achado, caixa
from .folha import chave

G = "Documentação"
TIPOS = (("FORMA", "fôrma"), ("PRT", "protensão"), ("ARM", "armação"), ("VIG", "armação"),
         ("LAJ", "armação"), ("FUND", "fundação"), ("LOC", "locação"))

CARIMBO = (("Cliente", "CLIENTE"), ("Obra", None), ("Responsável técnico", "RESP0NS.{0,2}VELT"),
           ("Registro profissional (RNP/CREA)", "RNP|CREA"), ("Projetista", "PR0JETISTA"),
           ("Escala", "ESCALA"), ("Data de emissão inicial", "EMISSA0INICIAL"),
           ("Data da revisão", "DATADAREVISA0"), ("Assunto", "ASSUNT0"), ("Folha", "F0LHA"),
           ("Quadro de revisões (descrição)", "DESCRI.A0"))
TECNICOS = (("Resistência do concreto (fck)", "FCK"), ("Relação água-cimento", "GUA-?CIMENT0"),
            ("Classe de agressividade ambiental", "AGRESSIVIDADE"),
            ("Módulo de elasticidade", "ELASTICIDADE"),
            ("Lista de normas técnicas de referência", "N0RMASTECNICAS|N0RMAST.CNICAS"))
POR_TIPO = {
    "armação": (("Cobrimentos nominais", "C0BRIMENT0"),
                ("Diâmetro dos pinos de dobramento", "PIN0SDED0BRAMENT0"),
                ("Quadro de aço", "P0SI.A0"), ("Resumo de aço", "RESUM0A.0")),
    "fôrma": (("Quadro de volume de concreto", "V0LUMEDEC0NCRET0|V0LUME.{0,12}M3"),
              ("Quadro de área de fôrmas", ".READEF0RMA|AREADEF0RMA"),
              ("Cargas adotadas", "CARREGAMENT0|CARGAS"),
              ("Legenda dos pilares", "LEGENDAD0SPILARES"),
              ("Notas / observações gerais", "N0TAS|0BSERVA.0ES"),
              ("Contraflechas", "C0NTRAFLECHA")),
    "protensão": (("Quadro de cabos", "PR0TENSA0:*A.0CP|CAB0.{0,12}C0MPRIMENT0"), ("Resumo de protensão", "RESUM0DEPR0TENSA0"),
                  ("Força de protensão", "F0R.AINICIALDEPR0TENSA0"),
                  ("Especificação da cordoalha", "CP190"),
                  ("Legenda das ancoragens", "LEGENDADASANC0RAGENS")),
}


def tipo_da_prancha(nome):
    n = nome.upper()
    return next((t for marca, t in TIPOS if marca in n), None)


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
    no_nome = re.search(r"-(R\d\d)(?![\dA-Z])", folha.nome.upper())
    carimbo = _no_carimbo(folha)
    linhas = {}
    for p in carimbo:
        m = re.fullmatch(r"R\d\d", p.texto.replace(" ", "").replace("O", "0"))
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


def conferir(folha):
    saida = []
    tipo = tipo_da_prancha(folha.nome)
    exigidos = list(CARIMBO) + list(TECNICOS) + list(POR_TIPO.get(tipo, ()))
    if tipo is None:
        saida.append(Achado(G, NAO_VERIFICAVEL, "Tipo de prancha não identificado pelo nome do arquivo",
                            "só foram conferidos os itens comuns"))
    presentes = []
    for item, padrao in exigidos:
        # "OBRA" sozinho é rótulo de carimbo; dentro de frase não conta
        achou = re.search(padrao, folha.tudo) if padrao else folha.achar(r"^0BRA:*$")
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
    if numero:
        grandes = [p for p in _no_carimbo(folha) if p.h > 10 and p.cy > folha.altura * 0.9
                   and re.fullmatch(r"\d{3}", p.texto.replace(" ", ""))]
        if grandes:
            lido = grandes[-1].texto.replace(" ", "")
            saida.append(Achado(G, CONFORME if lido == numero.group(1) else DIVERGENTE,
                                "Número da folha × nome do arquivo",
                                f"carimbo {lido}, arquivo {numero.group(1)}", caixa(grandes[-1])))
    return saida + _revisao(folha)
