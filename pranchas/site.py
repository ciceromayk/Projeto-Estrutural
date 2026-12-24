"""Monta o site estático: python -m pranchas.site [pasta]"""
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

PACOTE = Path(__file__).parent
# bibliotecas puras em Python que o Pyodide não traz; vão junto com o site, em versão fixa
RODAS = ("pdfplumber==0.11.10", "pdfminer.six==20260107")


def montar(destino):
    destino = Path(destino)
    rodas = destino / "rodas"
    rodas.mkdir(parents=True, exist_ok=True)
    for nome in ("index.html", "estilo.css", "app.js", "worker.js"):
        shutil.copy(PACOTE / "web" / nome, destino / nome)
    shutil.copy(PACOTE / "web" / "motor-navegador.js", destino / "motor.js")
    with zipfile.ZipFile(destino / "pranchas.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for arquivo in sorted([*PACOTE.glob("*.py"), PACOTE / "glifos.json"]):
            z.write(arquivo, f"pranchas/{arquivo.name}")
    subprocess.run([sys.executable, "-m", "pip", "download", "--quiet", "--no-deps", "--only-binary=:all:",
                    "--dest", str(rodas), *RODAS], check=True)
    (destino / "rodas.json").write_text(json.dumps(sorted(f"rodas/{r.name}" for r in rodas.glob("*.whl"))))
    (destino / ".nojekyll").touch()


if __name__ == "__main__":
    montar(sys.argv[1] if len(sys.argv) > 1 else "_site")
