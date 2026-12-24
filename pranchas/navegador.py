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

from .analise import AVISO, analisar, comparar_conjunto, nome_original


def analisar_bytes(dados, nome):
    corpo = bytes(dados.to_py() if hasattr(dados, "to_py") else dados)
    if not corpo.startswith(b"%PDF"):
        raise ValueError("o arquivo não é um PDF")
    with tempfile.TemporaryDirectory() as pasta:
        caminho = Path(pasta) / "prancha.pdf"
        caminho.write_bytes(corpo)
        relatorio = analisar(caminho, nome_original(nome))
    relatorio["aviso"] = AVISO
    return json.dumps(relatorio, ensure_ascii=False)


def conjunto(relatorios):
    return json.dumps(comparar_conjunto(json.loads(relatorios)), ensure_ascii=False)
