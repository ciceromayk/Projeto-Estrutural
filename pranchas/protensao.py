"""Quadro de cabos, resumo de protensão e identificação dos cabos em planta."""
import re

from .achados import CONFORME, DIVERGENTE, NAO_VERIFICAVEL, Achado, caixa
from .folha import chave

G = "Protensão"
# '"' repete as cordoalhas da linha de cima
CABO = re.compile(r"""^C(\d+)\s+(?:([1-4])\s*Ø?\s*12\.7|(["”“″'’]+(?:\s*["”“″'’]+)*))\s+(\d+)\s+(\d+\.\d)\s+(\d+\.\d)\s+(\d+)\s+(\d+)""")
# começo de uma linha do quadro que não casou inteira: nome do cabo seguido de pelo menos três valores
# (sem letras no resto: 'C40 A/C=0.45 ECI=32 GPA' é classe de concreto)
CABO_PARCIAL = re.compile(r"^C(\d+)\s+(?=[^A-NP-Z]*$)(?=(?:.*?\d+(?:\.\d+)?(?:\s|$)){3})(?:([1-4])\s*Ø?\s*12\.7)?", re.I)
# '5xC6 (2x3)'; rótulos vizinhos colados ('5xC6 5xC7' vira '5XC65XC7'): o número do cabo para antes da quantidade seguinte
ROTULO_EM_PLANTA = re.compile(r"(\d+)XC(\d+?)(?=\d+XC|(?!\d))(?:\((\d+)X([23]))?")
RESUMO = re.compile(r"^([1-4])\s*Ø\s*12\.7\s+(\d+(?:\.\d)?)\s+(\d\.\d{3})\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)")


def _texto(linha):
    t = " ".join(p.texto for p in linha).replace("|", "")
    return re.sub(r"(\d)\.\s+(\d)", r"\1.\2", t)


def conferir(folha, dados=None):
    titulos = folha.achar(r"RESUM0DEPR0TENSA0")
    if not titulos:
        return []
    # as tabelas ficam junto do título do resumo
    x0 = min(t.x0 for t in titulos) - folha.largura * 0.08
    x1 = max(t.x1 for t in titulos) + folha.largura * 0.08
    cabos, resumo, saida, anterior, nao_lidos = {}, {}, [], None, set()
    for linha in folha.linhas(x0, 0, x1, folha.altura):
        t = _texto(linha)
        m = CABO.match(t)
        if m:
            c, n, _, q, unit, total, a, p = m.groups()
            n = anterior = n or anterior
            if n is None:
                nao_lidos.add(int(c))
                continue
            cabos[int(c)] = (int(n), int(q), float(unit), float(total), int(a), int(p), caixa(*linha))
            continue
        m = CABO_PARCIAL.match(t)
        if m:
            nao_lidos.add(int(m.group(1)))
            anterior = m.group(2)   # o '"' da linha de baixo repete as cordoalhas desta, não as da anterior
            continue
        m = RESUMO.match(t)
        if m:
            n, comp, massa, kg, kg4, a, p = m.groups()
            resumo[int(n)] = (float(comp), float(massa), int(kg), int(kg4), int(a), int(p), caixa(*linha))
    if not cabos:
        return [Achado(G, NAO_VERIFICAVEL, "Quadro de cabos não lido")]

    # a numeração pode continuar de outra prancha ('C14' a 'C26'): só conta buraco no meio
    faltam = sorted(set(range(min(cabos), max(cabos) + 1)) - set(cabos) | (nao_lidos - set(cabos)))
    if faltam:
        saida.append(Achado(G, NAO_VERIFICAVEL, "Cabos fora da sequência ou não lidos",
                            ", ".join(f"C{c}" for c in faltam)))
    erros = 0
    for c, (n, q, unit, total, a, p, cx) in sorted(cabos.items()):
        erro = []
        if abs(n * q * unit - total) > n * q * 0.05 + 0.051:
            erro.append(f"{n} × {q} × {unit} m = {n * q * unit:.1f} m; quadro informa {total} m")
        if a != n * q or p != n * q:
            erro.append(f"ancoragens {a}/{p}; para {q} cabo(s) de {n} cordoalhas seriam {n * q}/{n * q}")
        if erro:
            erros += 1
            saida.append(Achado(G, DIVERGENTE, f"C{c}: quadro de cabos", "; ".join(erro), cx))
    if not erros:
        saida.append(Achado(G, CONFORME, f"Comprimentos e ancoragens dos {len(cabos)} cabos do quadro"))

    for n in sorted({v[0] for v in cabos.values()} | set(resumo)):
        item = f"Resumo de protensão {n} Ø12.7"
        if n not in resumo:
            saida.append(Achado(G, NAO_VERIFICAVEL, item, "linha do resumo não lida"))
            continue
        comp, massa, kg, kg4, a, p, cx = resumo[n]
        grupo = [v for v in cabos.values() if v[0] == n]
        erro, incerto = [], []
        soma = sum(v[3] for v in grupo)
        # cabo não lido só pode fazer a soma do quadro dar a menos
        nota = f" (há cabo não lido no quadro: {', '.join(f'C{c}' for c in faltam)})" if faltam else ""
        if abs(soma - comp) > (0.51 if comp == int(comp) else 0.11):   # resumo arredondado
            falta = faltam and soma < comp
            (incerto if falta else erro).append(f"comprimento: quadro soma {soma:.1f} m, resumo informa {comp} m"
                                                + (nota if falta else ""))
        if abs(comp * massa - kg) > 1:
            erro.append(f"peso: {comp} × {massa} = {comp * massa:.0f} kg, resumo informa {kg} kg")
        if abs(kg * 1.04 - kg4) > 1:
            erro.append(f"peso + 4%: seria {kg * 1.04:.0f} kg, resumo informa {kg4} kg")
        anc = (sum(v[4] for v in grupo), sum(v[5] for v in grupo))
        if anc != (a, p):
            falta = faltam and anc[0] <= a and anc[1] <= p
            (incerto if falta else erro).append(f"ancoragens: quadro soma {anc[0]}/{anc[1]}, resumo informa {a}/{p}"
                                                + (nota if falta else ""))
        saida.append(Achado(G, DIVERGENTE if erro else NAO_VERIFICAVEL if incerto else CONFORME, item,
                            "; ".join(erro + incerto), cx))
        if dados is not None:
            dados.setdefault("protensao", []).append(
                {"cordoalhas": n, "quadro_m": round(soma, 1), "resumo_m": comp, "kg": kg,
                 "ancoragens": f"{a}/{p}", "situacao": saida[-1].situacao})

    planta = {}
    for f in folha.frases:
        for m in re.finditer(ROTULO_EM_PLANTA, chave(f.texto)):
            planta.setdefault(int(m.group(2)), []).append((int(m.group(1)), m.group(4), f))
    if not planta:   # cabos identificados um a um, só com o nome
        # o rótulo do cabo é bem maior que as notas ('CABOS C21') e pode encostar numa cota ou nota
        def grossura(p):
            return (p.x1 - p.x0) if p.vertical else (p.y1 - p.y0)
        tipico = sorted(grossura(p) for p in folha.palavras)[len(folha.palavras) // 2]
        caixas = [v[6] for v in cabos.values()] + [v[6] for v in resumo.values()]
        tx0, ty0 = min(c[0] for c in caixas) - 20, min(c[1] for c in caixas) - 80
        tx1, ty1 = max(c[2] for c in caixas) + 20, max(c[3] for c in caixas) + 20
        # o quadro continua nas linhas que não foram lidas: a faixa dele, de cima a baixo, não é planta
        for p in folha.palavras:
            t = p.texto.strip()
            if (re.fullmatch(r"C\d+", t) and grossura(p) > 1.3 * tipico
                    and not (tx0 < p.cx < tx1 and (ty0 < p.cy < ty1 or not p.vertical))):
                planta.setdefault(int(t[1:]), []).append((1, None, p))
    certos, ausentes, lista = 0, [], []
    for c, (n, q, unit, total, a, p, cx) in sorted(cabos.items()):
        # uma linha por cabo para o comparativo; "diverge" se a planta ou a própria conta não baterem
        no_quadro = any(x.item == f"C{c}: quadro de cabos" for x in saida)
        nd = {int(v[1]) for v in planta.get(c, []) if v[1]}
        linha = {"cabo": f"C{c}", "cordoalhas": n, "cordoalhas_planta": "/".join(map(str, sorted(nd))) or None,
                 "quantidade": q, "quantidade_planta": sum(v[0] for v in planta[c]) if c in planta else None,
                 "unitario_m": unit, "total_m": total, "calculado_m": round(n * q * unit, 1),
                 "ancoragens": f"{a}/{p}", "situacao": DIVERGENTE if no_quadro else CONFORME}
        lista.append(linha)
        if c not in planta:
            ausentes.append(f"C{c}")
            if not no_quadro:
                linha["situacao"] = NAO_VERIFICAVEL
            continue
        qd = sum(v[0] for v in planta[c])
        nd = {int(v[1]) for v in planta[c] if v[1]}
        erro = []
        if qd != q:
            erro.append(f"planta indica {qd} cabo(s), quadro {q}")
        if nd and nd != {n}:
            erro.append(f"planta indica {'/'.join(map(str, sorted(nd)))} cordoalhas, quadro {n}")
        if erro:
            linha["situacao"] = DIVERGENTE
            saida.append(Achado(G, DIVERGENTE, f"C{c}: planta × quadro", "; ".join(erro),
                                caixa(*[v[2] for v in planta[c]])))
        else:
            certos += 1
    for c in sorted(set(planta) - set(cabos)):
        situacao = NAO_VERIFICAVEL if c in faltam else DIVERGENTE
        lista.append({"cabo": f"C{c}", "quantidade_planta": sum(v[0] for v in planta[c]), "situacao": situacao})
        saida.append(Achado(G, situacao, f"C{c}: linha do quadro não lida, planta × quadro não conferida" if c in faltam
                            else f"C{c} está na planta e falta no quadro", "",
                            caixa(planta[c][0][2])))
    if ausentes:
        saida.append(Achado(G, NAO_VERIFICAVEL, "Cabos do quadro não localizados na planta", ", ".join(ausentes)))
    if dados is not None:
        dados["cabos"] = {"certos": certos, "total": len(cabos)}
        dados["cabos_lista"] = lista
    if certos:
        saida.append(Achado(G, CONFORME, f"{certos} cabos conferem entre planta e quadro"))
    return saida
