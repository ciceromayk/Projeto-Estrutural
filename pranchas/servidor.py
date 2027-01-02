"""Interface web local: python -m pranchas.servidor [porta]"""
import base64
import io
import json
import sys
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pypdfium2

from .analise import AVISO, analisar, comparar_conjunto, extensao, nome_original, paginas

WEB = Path(__file__).parent / "web"
ARQUIVOS = {"/": ("index.html", "text/html"), "/estilo.css": ("estilo.css", "text/css"),
            "/app.js": ("app.js", "text/javascript"), "/relatorio.js": ("relatorio.js", "text/javascript"),
            "/revisoes.js": ("revisoes.js", "text/javascript"), "/motor.js": ("motor-servidor.js", "text/javascript")}
LIMITE = 50 * 1024 * 1024
LARGURA_IMAGEM = 3600


def imagem(caminho, numero=1):
    pdf = pypdfium2.PdfDocument(caminho)
    try:
        pagina = pdf[numero - 1]
        figura = pagina.render(scale=LARGURA_IMAGEM / pagina.get_width()).to_pil()
    finally:
        pdf.close()
    buf = io.BytesIO()
    figura.save(buf, "PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


class Servidor(BaseHTTPRequestHandler):
    def _enviar(self, codigo, corpo, tipo="application/json"):
        dados = corpo if isinstance(corpo, bytes) else json.dumps(corpo, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", f"{tipo}; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        arquivo = ARQUIVOS.get(urlparse(self.path).path)
        if arquivo:
            self._enviar(200, (WEB / arquivo[0]).read_bytes(), arquivo[1])
        else:
            self._enviar(404, {"erro": "não encontrado"})

    def do_POST(self):
        url = urlparse(self.path)
        tamanho = int(self.headers.get("Content-Length") or 0)
        if tamanho <= 0 or tamanho > LIMITE:
            return self._enviar(413, {"erro": "arquivo vazio ou maior que 50 MB"})
        corpo = self.rfile.read(tamanho)
        # só aceita pedidos da própria página (cabeçalho que outro site não consegue enviar)
        if self.headers.get("X-Pranchas") != "1":
            return self._enviar(403, {"erro": "origem não permitida"})
        try:
            if url.path == "/conjunto":
                return self._enviar(200, {"achados": comparar_conjunto(json.loads(corpo))})
            if url.path not in ("/analisar", "/paginas"):
                return self._enviar(404, {"erro": "não encontrado"})
            campos = parse_qs(url.query)
            nome = nome_original(campos.get("nome", ["prancha.pdf"])[0])
            pagina, total = (int(campos.get(c, ["1"])[0]) for c in ("pagina", "total"))
            tipo = extensao(corpo)
            with tempfile.TemporaryDirectory() as pasta:
                caminho = Path(pasta) / ("prancha" + tipo)
                caminho.write_bytes(corpo)
                if url.path == "/paginas":
                    return self._enviar(200, {"paginas": paginas(caminho)})
                if not 1 <= pagina <= paginas(caminho):
                    raise ValueError("página inexistente")
                relatorio = analisar(caminho, nome, pagina, total)
                if "imagem" not in relatorio:   # DXF e DWG já trazem o desenho em SVG
                    relatorio["imagem"] = imagem(caminho, pagina)
            relatorio["aviso"] = AVISO
            self._enviar(200, relatorio)
        except ValueError as erro:
            self._enviar(422, {"erro": str(erro)})
        except Exception as erro:   # o usuário precisa ver a falha na tela
            self.log_error("falha: %r", erro)
            self._enviar(500, {"erro": f"falha ao analisar: {erro}"})


def main():
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print(f"Abra http://127.0.0.1:{porta} no navegador (Ctrl+C encerra).")
    ThreadingHTTPServer(("127.0.0.1", porta), Servidor).serve_forever()


if __name__ == "__main__":
    main()
