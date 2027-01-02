"""Junta as conferências de uma prancha e compara o conjunto."""
import base64
import re
from pathlib import Path

from . import aco, cad, concreto, documentos, protensao
from .achados import AUSENTE, CONFORME, DIVERGENTE, NAO_VERIFICAVEL, Achado
from .folha import Folha
from .texto import abrir, contar_paginas

AVISO = ("Conferência automática de documentação. Os resultados são estimativas técnicas, não avaliam "
         "dimensionamento nem solução estrutural e exigem revisão humana antes de qualquer uso em obra.")


def nome_original(caminho):
    # anexos podem chegar com um prefixo aleatório: 'a7c2d2c8-310-...'
    return re.sub(r"^[0-9a-f]{8}-", "", Path(caminho).name)


def extensao(corpo):
    """Tipo do arquivo pelo conteúdo, não pelo nome."""
    if corpo.startswith(b"%PDF"):
        return ".pdf"
    if corpo.startswith(b"AC10"):
        return ".dwg"
    if corpo.startswith(b"AutoCAD Binary DXF") or b"SECTION" in corpo[:4096]:
        return ".dxf"
    raise ValueError("o arquivo não é PDF, DWG nem DXF")


def analisar_folha(folha):
    achados = documentos.conferir(folha)
    quadro = aco.ler_quadro(folha)
    quantitativos = {}
    if quadro:
        achados += aco.conferir_quadro(quadro)
        achados += aco.conferir_resumo(quadro, quantitativos)
        achados += aco.conferir_desenho(folha, quadro, quantitativos)
    elif (documentos.tipo_da_prancha(folha.nome, folha) in ("armação", "protensão")
          and not documentos.so_detalhes(folha) and not documentos.tem_telas(folha)):
        achados.append(Achado("Quadro de aço", NAO_VERIFICAVEL, "Quadro de aço não localizado"))
    achados += protensao.conferir(folha, quantitativos)
    achados += concreto.conferir(folha)
    if quadro:   # se o quadro foi lido ele existe, qualquer que seja o rótulo da coluna
        lidos = {"Quadro de aço"} | ({"Resumo de aço"} if quadro.resumo else set())
        achados = [a for a in achados if not (a.grupo == "Documentação" and a.item in lidos)]
    errados = [a.item for a in achados if a.item.startswith("Título errado no quadro")]
    achados = [a for a in achados if not (a.item == "Título de grupo repetido no quadro"
               and any(a.detalhe.split("”")[0].lstrip("“") in e for e in errados))]
    # "divergente" é só valor que não bate; problema de carimbo ou texto conta como informação ausente
    for a in achados:
        if a.grupo == "Documentação" and a.situacao == DIVERGENTE:
            a.situacao = AUSENTE
    ordem = {DIVERGENTE: 0, AUSENTE: 1, NAO_VERIFICAVEL: 2, CONFORME: 3}
    # quantitativos primeiro: é neles que a conferência se concentra
    grupos = ["Desenho × quadro", "Protensão", "Quadro de aço", "Resumo de aço", "Concreto", "Documentação"]
    achados.sort(key=lambda a: (ordem[a.situacao], grupos.index(a.grupo)))
    return {"nome": folha.nome, "tipo": documentos.tipo_da_prancha(folha.nome, folha),
            "largura": folha.largura, "altura": folha.altura,
            "valores": documentos.valores_de_projeto(folha),
            "normas": {n: sorted(a) for n, a in documentos.edicoes_de_normas(folha).items()},
            "resumo": {s: sum(a.situacao == s for a in achados) for s in ordem},
            "especificacao": concreto.quadro(folha), "cep": _cep_projetista(folha),
            "gerais": documentos.gerais_presentes(folha),
            "quantitativos": quantitativos,
            # para o conjunto achar o mesmo problema de documentação repetido em muitas pranchas
            "pendencias_doc": [[a.item, a.detalhe, a.situacao] for a in achados
                               if a.grupo == "Documentação" and a.situacao != CONFORME],
            "achados": [a.dicio() for a in achados]}


def _cep_projetista(folha):
    for f in folha.frases:
        m = re.search(r"CEP\s*:?\s*(\d{5}-\d{3})", f.texto)
        if m and f.x0 > folha.largura * 0.75:
            return m.group(1)
    return ""


def _numero(nome):
    if "(pág. " in nome:   # várias pranchas no mesmo arquivo: o número do nome não as distingue
        return None
    m = re.match(r"\D*?0*(\d+)-", nome)
    return int(m.group(1)) if m else None


def _gerais(relatorios):
    """Informações que bastam em uma prancha: só acusa o que não está em nenhuma."""
    onde = {item: [r["nome"] for r in relatorios if item in r.get("gerais", [])]
            for item, _ in documentos.GERAIS}
    faltam = [i for i, nomes in onde.items() if not nomes]
    ha = [i for i, nomes in onde.items() if nomes]
    saida = []
    if faltam:
        saida.append({"situacao": AUSENTE, "item": "Informações gerais não encontradas em nenhuma prancha enviada",
                      "detalhe": ", ".join(faltam)})
    if ha:
        saida.append({"situacao": CONFORME, "item": f"{len(ha)} informações gerais presentes no conjunto",
                      "detalhe": ", ".join(ha)})
    return saida


def _repetidos(relatorios, minimo=3):
    """O mesmo problema de documentação em boa parte do conjunto vem do modelo de carimbo: um item só, com
    as pranchas que fogem dele. 'agrupa' lista os pares (item, detalhe) que a interface tira de cada prancha."""
    total = len(relatorios)
    base = lambda d: re.sub(r" na prancha de .*$", "", d)
    grupos = {}
    for r in relatorios:
        for item, detalhe, situacao in r.get("pendencias_doc", []):
            g = grupos.setdefault((item, base(detalhe)), {"situacao": situacao, "pranchas": [], "pares": set()})
            if r["nome"] not in g["pranchas"]:
                g["pranchas"].append(r["nome"])
            g["pares"].add((item, detalhe))
    saida = []
    for (item, detalhe), g in sorted(grupos.items(), key=lambda kv: -len(kv[1]["pranchas"])):
        n = len(g["pranchas"])
        if n < minimo or 2 * n < total:
            continue
        sem = [r["nome"] for r in relatorios if r["nome"] not in g["pranchas"]]
        if not sem:
            fora = "em todas as pranchas enviadas"
        elif len(sem) <= 10:
            fora = "não ocorre em " + ", ".join(sem)
        else:   # muitas exceções: diz onde ele está, pelo número da prancha
            fora = f"não ocorre em {len(sem)} pranchas; ocorre em " + ", ".join(
                n if _numero(n) is None else str(_numero(n)) for n in g["pranchas"])
        saida.append({"situacao": g["situacao"], "grupo": "Documentação",
                      "item": f"{item}: em {n} de {total} pranchas",
                      "detalhe": f"{detalhe + ' · ' if detalhe else ''}repetido no conjunto, provável modelo de "
                                 f"carimbo; {fora}",
                      "agrupa": {"pranchas": g["pranchas"], "pares": sorted(g["pares"])}})
    return saida


def _especificacoes(relatorios):
    """Quadros de concreto que não batem entre si, e escritórios com endereços diferentes."""
    linhas, ceps = {}, {}
    for r in relatorios:
        for l in r.get("especificacao", []):
            valor = f"{l['classe']}, a/c {l['ac']}, Eci {l['eci']} GPa"
            linhas.setdefault((l["secao"], l["faixa"]), {}).setdefault(valor, []).append(r["nome"])
        if r.get("cep"):
            ceps.setdefault(r["cep"], []).append(r["nome"])
    saida, iguais = [], 0
    for (secao, trecho), valores in linhas.items():
        if len(valores) > 1:
            saida.append({"situacao": DIVERGENTE, "item": f"Concreto de {secao} {trecho} diferente entre pranchas",
                          "detalhe": "; ".join(f"{v}: {', '.join(n)}" for v, n in valores.items())})
        elif len(next(iter(valores.values()))) > 1:
            iguais += 1
    if iguais:
        saida.append({"situacao": CONFORME, "item": "Quadros de concreto iguais entre pranchas",
                      "detalhe": f"{iguais} linha(s) repetida(s) em mais de uma prancha"})
    if len(ceps) > 1:
        saida.append({"situacao": AUSENTE, "item": "Endereço do projetista diferente entre carimbos",
                      "detalhe": "; ".join(f"CEP {c}: {', '.join(n)}" for c, n in ceps.items())})
    return saida


def paginas(caminho):
    """Número de pranchas do arquivo: cada página do PDF é uma; DXF e DWG têm uma só."""
    return 1 if Path(caminho).suffix.lower() in (".dxf", ".dwg") else contar_paginas(caminho)


def nome_da_pagina(nome, pagina, total):
    return f"{nome} (pág. {pagina})" if total > 1 else nome


def analisar(caminho, nome=None, pagina=1, total=1):
    nome = nome_da_pagina(nome or nome_original(caminho), pagina, total)
    svg = None
    if Path(caminho).suffix.lower() in (".dxf", ".dwg"):
        largura, altura, palavras, svg = cad.abrir(caminho)
    else:
        largura, altura, palavras = abrir(caminho, pagina)
    if len(palavras) < 50:
        raise ValueError("Quase nenhum texto reconhecido. O leitor atende PDFs vetoriais plotados pelo TQS; "
                         "pranchas escaneadas ou de outro software ainda não são suportadas.")
    relatorio = analisar_folha(Folha(nome, largura, altura, palavras, pagina))
    if svg:
        relatorio["imagem"] = "data:image/svg+xml;base64," + base64.b64encode(svg.encode()).decode()
    return relatorio


def comparar_conjunto(relatorios):
    """Valores de projeto que mudam de uma prancha para outra."""
    saida = []
    for campo in ("fck (MPa)", "a/c", "CAA", "Eci (GPa)"):
        valores = {}
        for r in relatorios:
            if campo in r["valores"]:
                valores.setdefault(r["valores"][campo], []).append(r["nome"])
        if len(valores) > 1:
            saida.append({"situacao": DIVERGENTE, "item": f"{campo} diferente entre pranchas",
                          "detalhe": "; ".join(f"{v}: {', '.join(n)}" for v, n in valores.items())})
        elif valores:
            v, nomes = next(iter(valores.items()))
            saida.append({"situacao": CONFORME, "item": f"{campo} = {v}",
                          "detalhe": f"igual em {len(nomes)} prancha(s)"})
    normas = {}
    for r in relatorios:
        for numero, anos in r.get("normas", {}).items():
            for ano in anos:
                normas.setdefault(numero, {}).setdefault(ano, []).append(r["nome"])
    for numero, anos in sorted(normas.items()):
        if len(anos) > 1:
            saida.append({"situacao": DIVERGENTE, "item": f"NBR {numero} com edições diferentes no conjunto",
                          "detalhe": "; ".join(f"{a}: {', '.join(n)}" for a, n in sorted(anos.items()))})
    return _repetidos(relatorios) + saida + _especificacoes(relatorios) + _gerais(relatorios)
