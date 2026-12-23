"""Uso: python -m pranchas arquivo.pdf [outro.pdf ...]"""
import sys

from .analise import AVISO, analisar, comparar_conjunto

if len(sys.argv) < 2:
    sys.exit(__doc__)
relatorios = []
for caminho in sys.argv[1:]:
    r = analisar(caminho)
    relatorios.append(r)
    print(f"\n## {r['nome']} ({r['tipo'] or 'tipo não identificado'})")
    print("  " + " | ".join(f"{k}: {v}" for k, v in r["resumo"].items()))
    for a in r["achados"]:
        print(f"  [{a['situacao']}] {a['grupo']} — {a['item']}" + (f": {a['detalhe']}" if a["detalhe"] else ""))
if len(relatorios) > 1:
    print("\n## Conjunto")
    for a in comparar_conjunto(relatorios):
        print(f"  [{a['situacao']}] {a['item']}: {a['detalhe']}")
print("\n" + AVISO)
