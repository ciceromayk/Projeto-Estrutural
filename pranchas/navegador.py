"""Ponte para rodar o motor dentro do navegador (Pyodide)."""
import json
import sys
import tempfile
import types
from pathlib import Path

# o pdfplumber importa o pypdfium2 só para gerar imagens; no navegador quem desenha é o pdf.js
try:
    import pypdfium2  # noqa: F401
except ImportError:
    sys.modules["pypdfium2"] = types.ModuleType("pypdfium2")

from .analise import AVISO, analisar, comparar_conjunto, extensao, nome_original, paginas


def _no_disco(dados, pasta):
    corpo = bytes(dados.to_py() if hasattr(dados, "to_py") else dados)
    caminho = Path(pasta) / ("prancha" + extensao(corpo))
    caminho.write_bytes(corpo)
    return caminho


def contar(dados):
    with tempfile.TemporaryDirectory() as pasta:
        return paginas(_no_disco(dados, pasta))


def analisar_bytes(dados, nome, pagina=1, total=1):
    with tempfile.TemporaryDirectory() as pasta:
        relatorio = analisar(_no_disco(dados, pasta), nome_original(nome), pagina, total)
    relatorio["aviso"] = AVISO
    return json.dumps(relatorio, ensure_ascii=False)


def conjunto(relatorios):
    return json.dumps(comparar_conjunto(json.loads(relatorios)), ensure_ascii=False)
