"""Junta as conferências de uma prancha e compara o conjunto."""
import re
from pathlib import Path

from . import aco, documentos, protensao
from .achados import AUSENTE, CONFORME, DIVERGENTE, NAO_VERIFICAVEL, Achado
from .folha import Folha
from .texto import abrir

AVISO = ("Conferência automática de documentação. Os resultados são estimativas técnicas, não avaliam "
         "dimensionamento nem solução estrutural e exigem revisão humana antes de qualquer uso em obra.")


def nome_original(caminho):
    # anexos podem chegar com um prefixo aleatório: 'a7c2d2c8-310-...'
    return re.sub(r"^[0-9a-f]{8}-", "", Path(caminho).name)


def analisar_folha(folha):
    achados = documentos.conferir(folha)
    quadro = aco.ler_quadro(folha)
    if quadro:
        achados += aco.conferir_quadro(quadro)
        achados += aco.conferir_resumo(quadro)
        achados += aco.conferir_desenho(folha, quadro)
    elif documentos.tipo_da_prancha(folha.nome) in ("armação", "protensão"):
        achados.append(Achado("Quadro de aço", NAO_VERIFICAVEL, "Quadro de aço não localizado"))
    achados += protensao.conferir(folha)
    if quadro:   # se o quadro foi lido ele existe, qualquer que seja o rótulo da coluna
        lidos = {"Quadro de aço"} | ({"Resumo de aço"} if quadro.resumo else set())
        achados = [a for a in achados if not (a.grupo == "Documentação" and a.item in lidos)]
    errados = [a.item for a in achados if a.item.startswith("Título errado no quadro")]
    achados = [a for a in achados if not (a.item == "Título de grupo repetido no quadro"
               and any(a.detalhe.split("”")[0].lstrip("“") in e for e in errados))]
    ordem = {DIVERGENTE: 0, AUSENTE: 1, NAO_VERIFICAVEL: 2, CONFORME: 3}
    achados.sort(key=lambda a: ordem[a.situacao])
    return {"nome": folha.nome, "tipo": documentos.tipo_da_prancha(folha.nome),
            "largura": folha.largura, "altura": folha.altura,
            "valores": documentos.valores_de_projeto(folha),
            "normas": {n: sorted(a) for n, a in documentos.edicoes_de_normas(folha).items()},
            "resumo": {s: sum(a.situacao == s for a in achados) for s in ordem},
            "achados": [a.dicio() for a in achados]}


def analisar(caminho, nome=None):
    nome = nome or nome_original(caminho)
    largura, altura, palavras = abrir(caminho)
    if len(palavras) < 50:
        raise ValueError("Quase nenhum texto reconhecido. O leitor atende PDFs vetoriais plotados pelo TQS; "
                         "pranchas escaneadas ou de outro software ainda não são suportadas.")
    return analisar_folha(Folha(nome, largura, altura, palavras))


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
    return saida
