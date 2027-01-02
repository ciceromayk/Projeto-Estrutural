"""Monta o site estático: python -m pranchas.site [pasta]"""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

PACOTE = Path(__file__).parent
# bibliotecas puras em Python que o Pyodide não traz; vão junto com o site, em versão fixa
RODAS = {"rodas": ("pdfplumber==0.11.10", "pdfminer.six==20260107"),
         "rodas-cad": ("ezdxf==1.4.5",)}   # só baixadas pela página ao abrir DXF ou DWG


def montar(destino):
    destino = Path(destino)
    destino.mkdir(parents=True, exist_ok=True)
    for nome in ("index.html", "estilo.css", "app.js", "relatorio.js", "revisoes.js", "worker.js"):
        shutil.copy(PACOTE / "web" / nome, destino / nome)
    shutil.copy(PACOTE / "web" / "motor-navegador.js", destino / "motor.js")
    with zipfile.ZipFile(destino / "pranchas.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for arquivo in sorted([*PACOTE.glob("*.py"), PACOTE / "glifos.json"]):
            z.write(arquivo, f"pranchas/{arquivo.name}")
    for grupo, pacotes in RODAS.items():
        pasta = destino / grupo
        pasta.mkdir(exist_ok=True)
        subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
                        "--platform", "any", "--dest", str(pasta), *pacotes], check=True)
        (destino / f"{grupo}.json").write_text(json.dumps(sorted(f"{grupo}/{r.name}" for r in pasta.glob("*.whl"))))
    (destino / ".nojekyll").touch()


if __name__ == "__main__":
    montar(sys.argv[1] if len(sys.argv) > 1 else "_site")
