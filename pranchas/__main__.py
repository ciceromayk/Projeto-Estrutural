"""Uso: python -m pranchas arquivo.pdf [outro.pdf ...]"""
import sys

from .analise import AVISO, analisar, comparar_conjunto, paginas

if len(sys.argv) < 2:
    sys.exit(__doc__)
relatorios = []
for caminho, pagina, total in ((c, p, n) for c in sys.argv[1:] for n in [paginas(c)] for p in range(1, n + 1)):
    try:
        r = analisar(caminho, None, pagina, total)
    except ValueError as erro:
        if total == 1:
            raise
        print(f"\n## {caminho} (pág. {pagina}): não analisada. {erro}")   # capa ou memorial no meio das pranchas
        continue
    relatorios.append(r)
    print(f"\n## {r['nome']} ({r['tipo'] or 'tipo não identificado'})")
    print("  " + " | ".join(f"{k}: {v}" for k, v in r["resumo"].items()))
    for a in r["achados"]:
        print(f"  [{a['situacao']}] {a['grupo']} — {a['item']}" + (f": {a['detalhe']}" if a["detalhe"] else ""))
if relatorios:
    print("\n## Conjunto")
    for a in comparar_conjunto(relatorios):
        print(f"  [{a['situacao']}] {a['item']}: {a['detalhe']}")
print("\n" + AVISO)
