"""Testes com dados fictícios: nenhuma prancha de cliente entra no repositório."""
import json
import math
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from pranchas import aco, analise, cad, concreto, documentos, protensao
from pranchas.folha import Folha, chave
from pranchas import texto
from pranchas.texto import Palavra, ler_palavras

DIC = json.loads((Path(aco.__file__).parent / "glifos.json").read_text(encoding="utf-8"))
GLIFO = {}
for rotulo, segmentos in DIC:
    GLIFO.setdefault(rotulo, segmentos)
# o "=" não está no dicionário: o leitor o reconhece pelas duas barras
GLIFO["="] = [[0.0, 0.3, 0.6, 0.3], [0.0, 0.6, 0.6, 0.6]]


class Pagina:
    """Desenha texto com os próprios traços do dicionário, como o plot do TQS."""

    def __init__(self):
        self.lines, self.curves = [], []

    def escrever(self, texto, x, y, altura=6.0):
        referencia = max(max(s[1], s[3]) for s in GLIFO["0"])
        for c in texto:
            if c != " ":
                k = altura / referencia
                base = max(max(s[1], s[3]) for s in GLIFO["0" if c == "=" else c])
                for x0, y0, x1, y1 in GLIFO[c]:
                    self.lines.append({"linewidth": 0.24, "pts": [(x + x0 * k, y + altura + (y0 - base) * k),
                                                                  (x + x1 * k, y + altura + (y1 - base) * k)]})
            x += altura


def girar(pagina, graus, cx, cy):
    """Gira tudo o que já foi desenhado na página em torno de (cx, cy); graus positivos descem à direita."""
    c, s = math.cos(math.radians(graus)), math.sin(math.radians(graus))
    for obj in pagina.lines:
        obj["pts"] = [(cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c) for x, y in obj["pts"]]


def palavra(texto, x, y, h=6.0):
    return Palavra(texto, x, y, x + len(texto) * h * 0.8, y + h)


def folha_de_armacao(total_no_quadro="7000", quant_no_desenho="20", nome="310-EXEMPLO-ARM-R00.PDF"):
    ps = [palavra("P101", 100, 50, 17), palavra(f"{quant_no_desenho} N1 Ø 10 C=350", 100, 200)]
    colunas = {"TIPO": 2000, "POSIÇÃO": 2050, "BITOLA": 2100, "QUANT.": 2160, "UNIT.": 2210, "TOTAL": 2270}
    ps += [palavra(t, x, 40) for t, x in colunas.items()]
    ps.append(palavra("P101", 2000, 70))
    for t, x in zip(("50A", "1", "10", "20", "350", total_no_quadro), (2000, 2062, 2100, 2174, 2215, 2275)):
        ps.append(palavra(t, x, 85))
    ps.append(palavra("RESUMO AÇO", 2060, 130))
    for t, x in zip(("50A", "10", "70", "43"), (2000, 2100, 2180, 2275)):
        ps.append(palavra(t, x, 150))
    ps.append(palavra("PESO TOTAL 50A = 43 KGF", 2000, 170))
    return Folha(nome, 2384, 1684, ps)


def conferir(folha):
    q = aco.ler_quadro(folha)
    return aco.conferir_quadro(q) + aco.conferir_resumo(q) + aco.conferir_desenho(folha, q)


def divergencias(achados):
    return [a for a in achados if a.situacao == "divergente"]


class TestLeitor(unittest.TestCase):
    def test_le_texto_desenhado_com_tracos(self):
        pagina = Pagina()
        pagina.escrever("17 N3 C=183", 100, 100)
        lido = " ".join(p.texto for p in sorted(ler_palavras(pagina), key=lambda p: p.x0))
        self.assertEqual(chave(lido), chave("17 N3 C=183"))


    def test_i_minusculo_nao_e_dois_pontos(self):
        pingo = [(0.3, 0.0, 0.5, 0.0), (0.3, 0.4, 0.5, 0.4)]
        haste = [(0.4, 1.7, 0.4, 5.0), (0.3, 1.7, 0.5, 1.7)]
        i = texto.Simbolo(0.3, 0.0, 0.5, 5.0, 0.2, np.array(pingo + haste))
        self.assertIsNone(texto._composto(i))
        dois_pontos = texto.Simbolo(0.3, 0.0, 0.5, 5.0, 0.2, np.array(
            [(0.3, 0.0, 0.5, 0.0), (0.3, 0.6, 0.5, 0.6), (0.3, 4.4, 0.5, 4.4), (0.3, 5.0, 0.5, 5.0)]))
        self.assertEqual(texto._composto(dois_pontos), ":")

    def test_perna_do_p_minusculo_fica_na_palavra(self):
        def simbolo(x, y0, y1):
            return texto.Simbolo(x, y0, x + 2.6, y1, 0.2, np.array([(x, y0, x + 2.6, y1)]))
        # 'p' desce 1,6 abaixo da base; 'o' e 's' ficam na altura x
        itens = [(simbolo(100.0, 64.6, 69.5), "P"), (simbolo(105.2, 64.6, 67.9), "O"),
                 (simbolo(110.4, 64.6, 67.9), "S")]
        linhas = texto._linhas(itens)
        self.assertEqual([texto._montar(l)[0] for l in linhas], ["POS"])

    def test_chamada_ao_longo_de_barra_inclinada(self):
        pagina = Pagina()
        pagina.escrever("12 N4 Ø 8 C=625", 100, 100)
        # a barra: linha longa na mesma direção do texto
        pagina.lines.append({"linewidth": 0.5, "pts": [(60, 110), (1000, 110)]})
        girar(pagina, -20, 100, 100)
        lidas = [p for p in ler_palavras(pagina) if p.inclinada]
        self.assertEqual([chave(p.texto) for p in lidas], [chave("12 N4 Ø 8 C=625")])

    def test_frase_com_base_que_sobe_aos_poucos(self):
        # cada palavra 0,8 acima da anterior: a frase segue a barra, não a primeira palavra
        ps = [Palavra(t, x, 100 - 0.8 * i, x + 3.5 * len(t), 104 - 0.8 * i)
              for i, (t, x) in enumerate((("12", 100), ("N11", 109), ("Ø", 124), ("16", 130), ("C=655", 140)))]
        self.assertEqual([f.texto for f in Folha("x.pdf", 2000, 1000, ps).frases], ["12 N11 Ø 16 C=655"])

    def test_rotulo_grande_de_laje_nao_entra_na_chamada(self):
        def arq(*a):   # texto do arquivo, com a altura da fonte
            return Palavra(*a, do_arquivo=True)
        # 'L4' (letra 10) cruza a chamada (letra 7) na mesma base; a chamada fica inteira e o rótulo à parte
        ps = [arq("N3", 100, 93, 114, 100), arq("8", 118, 93, 123, 100), arq("Ø", 126, 94, 131, 99),
              arq("L", 130, 90, 136, 100), arq("4", 137, 90, 143, 100),
              arq("6.3", 134, 93, 150, 100), arq("C=579", 154, 93, 184, 100)]
        frases = sorted(f.texto for f in Folha("x.pdf", 2000, 1000, ps).frases)
        self.assertEqual(frases, ["L 4", "N3 8 Ø 6.3 C=579"])
        # no carimbo a letra muda aos poucos: '22/08/2025 EMISSAO INICIAL' é uma linha só
        ps = [arq("22/08/2025", 100, 91.6, 155, 100), arq("EMISSAO", 160, 93.2, 198, 100),
              arq("INICIAL", 206, 94.4, 242, 100)]
        self.assertEqual([f.texto for f in Folha("x.pdf", 2000, 1000, ps).frases], ["22/08/2025 EMISSAO INICIAL"])
        # 'N3' e '4' encostados no texto do arquivo são a marca 'N34' da barra
        ps = [arq("N3", 100, 93, 114, 100), arq("4", 114, 93, 118, 100), arq("10", 122, 93, 130, 100)]
        self.assertEqual([f.texto for f in Folha("x.pdf", 2000, 1000, ps).frases], ["N34 10"])
        # lido dos traços, a altura é a da tinta e não separa as palavras
        ps = [Palavra("N3", 100, 93, 114, 100), Palavra("L", 130, 90, 136, 100)]
        self.assertEqual([f.texto for f in Folha("x.pdf", 2000, 1000, ps).frases], ["N3 L"])

    def test_palavra_minuscula_sem_espacos_falsos(self):
        def simbolo(x):
            return texto.Simbolo(x, 64.6, x + 2.6, 67.9, 0.2, np.array([(x, 64.6, x + 2.6, 67.9)]))
        # passo de 5,2 com letra de 3,3 de altura: 'com', não 'c o m'; com espaço de dois passos
        linha = {"g": [(simbolo(100.0), "C"), (simbolo(105.2), "O"), (simbolo(110.4), "M"),
                       (simbolo(120.8), "D"), (simbolo(126.0), "A")], "h": 3.3}
        self.assertEqual(texto._montar(linha)[0], "COM DA")
        # duas letras soltas: o único intervalo não vira passo
        par = {"g": [(simbolo(100.0), "A"), (simbolo(105.2), "B")], "h": 3.3}
        self.assertEqual(texto._montar(par)[0], "A B")


class TestAco(unittest.TestCase):
    def test_titulo_quadro_logo_acima_nao_vira_coluna_de_quantidade(self):
        folha = folha_de_armacao()
        titulo = palavra("QUADRO DE AÇO".split()[0], 2400, 34.5)
        q = aco.ler_quadro(Folha(folha.nome, 2384, 1684, folha.palavras + [titulo]))
        self.assertEqual(q.grupos[0].linhas[0].quant, 20)
        self.assertEqual(q.ilegiveis, [])

    def test_dados_das_tabelas_de_quantitativos(self):
        folha = folha_de_armacao()
        q = aco.ler_quadro(folha)
        dados = {}
        aco.conferir_resumo(q, dados)
        aco.conferir_desenho(folha, q, dados)
        self.assertEqual(dados["armadura"]["total"], sum(len(g.linhas) for g in q.grupos))
        self.assertTrue(dados["aco"])
        for linha in dados["aco"]:
            self.assertEqual(set(linha), {"aco", "bitola", "quadro_m", "resumo_m", "kg", "situacao"})

    def test_prancha_coerente_nao_tem_divergencia(self):
        self.assertEqual(divergencias(conferir(folha_de_armacao())), [])

    def test_total_errado_no_quadro(self):
        itens = [a.item for a in divergencias(conferir(folha_de_armacao(total_no_quadro="7500")))]
        self.assertTrue(any("quantidade × unitário" in i for i in itens), itens)

    def test_quantidade_diferente_no_desenho(self):
        achados = divergencias(conferir(folha_de_armacao(quant_no_desenho="18")))
        self.assertEqual([a.item for a in achados], ["P101 N1"])
        self.assertIn("18", achados[0].detalhe)


class TestNorcalc(unittest.TestCase):
    """Chamada com a posição antes da quantidade e texto vindo do arquivo."""

    def folha(self, chamadas, do_arquivo=True):
        ps = [palavra("V1 14X50", 100, 50, 17)] + chamadas
        colunas = {"AÇO": 2000, "POS": 2050, "BIT": 2100, "QUANT": 2160, "UNIT": 2210, "TOTAL": 2270}
        ps += [palavra(t, x, 40) for t, x in colunas.items()]
        ps.append(palavra("V1", 2000, 70))
        for y, linha in ((85, ("50A", "1", "10", "20", "350", "7000")), (95, ("50A", "2", "8", "4", "200", "800"))):
            for t, x in zip(linha, (2000, 2062, 2100, 2174, 2215, 2275)):
                ps.append(palavra(t, x, y))
        for p in ps:
            p.do_arquivo = do_arquivo
        return Folha("335-EXEMPLO-VIG-R00.PDF", 2384, 1684, ps)

    def test_comprimento_na_linha_de_baixo(self):
        f = self.folha([palavra("N1 20 Ø 10", 100, 200), palavra("C/15 C=350", 100, 206.5),
                        palavra("N2 4 Ø 8 C=200", 100, 260)])
        achados = aco.conferir_desenho(f, aco.ler_quadro(f))
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any(a.item.startswith("2 posições conferem") for a in achados))

    def test_pilar_repetido_em_pavimentos_soma_as_chamadas(self):
        # P3 em dois pavimentos: 10x2 + 5x2 = 30 barras de N1. Em pé, cada chamada tem o comprimento
        # na linha seguinte, alinhado pelo começo (embaixo); o 'x' miúdo pode não ser lido ('5 2 N1')
        def em_pe(texto, x, y_base, comprimento=12.0):
            return Palavra(texto, x, y_base - comprimento, x + 5.6, y_base, True)
        chamadas = [em_pe("10X2 N1 Ø 10", 100, 300, 60), em_pe("C/20 C=350", 107, 300, 30),
                    em_pe("5 2 N1 Ø 10", 100, 600, 55), em_pe("C18 C=350", 107, 600, 28)]
        f = self.folha(chamadas, do_arquivo=False)
        q = aco.ler_quadro(f)
        cs = sorted((c.pos, c.quant, c.comp) for c in aco.chamadas(f, q) if c.pos == 1)
        self.assertEqual(cs, [(1, 10, 350), (1, 20, 350)])
        # a conta da quantidade aparece no apontamento, do pavimento de baixo para o de cima
        self.assertEqual(aco._soma(f, [c for c in aco.chamadas(f, q) if c.pos == 1]), "5×2 + 10×2 = 30")

    def test_chamada_agrupada_confere_so_quantidade(self):
        # escada: '20 N1 N2 C/10' diz 20 barras de cada posição, sem bitola nem comprimento
        f = self.folha([palavra("20 N1 N2 C/10", 100, 200)], do_arquivo=False)
        achados = aco.conferir_desenho(f, aco.ler_quadro(f))
        self.assertTrue(any(a.item == "1 posições conferem só em quantidade" for a in achados))
        self.assertEqual([a.detalhe for a in divergencias(achados)],
                         ["quantidade no desenho 20, no quadro 4 (chamada agrupada: “20 N1 N2 C/10”)"])

    def test_posicao_que_nao_aparece_no_detalhe(self):
        chamadas = [palavra("N1 20 Ø 10 C=350", 100, 200)]
        achados = aco.conferir_desenho(self.folha(chamadas), aco.ler_quadro(self.folha(chamadas)))
        self.assertEqual([a.item for a in divergencias(achados)], ["V1 N2 está no quadro e falta no desenho"])
        # o outro lado da comparação: o detalhe do desenho onde a posição deveria estar
        falta = divergencias(achados)[0]
        self.assertEqual(falta.outra_legenda, "Detalhe “V1 14X50” no desenho")
        self.assertLess(falta.outra_caixa[0], 300)
        # lido dos traços, a falta pode ser falha de leitura: fica para conferir à mão
        f = self.folha([palavra("N1 20 Ø 10 C=350", 100, 200)], do_arquivo=False)
        achados = aco.conferir_desenho(f, aco.ler_quadro(f))
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any(a.item == "V1 N2" and a.situacao == "não verificável" for a in achados))

    def test_texto_inclinado_nao_cola_no_vizinho(self):
        # a caixa da diagonal é alta: não pode servir de medida para juntar o texto horizontal ao lado
        inclinada = Palavra("N3 26 Ø 8", 100, 100, 160, 140, inclinada=True)
        vizinho = palavra("COTA 12", 165, 131, 5)
        frases = sorted(f.texto for f in Folha("x.pdf", 2384, 1684, [inclinada, vizinho]).frases)
        self.assertEqual(frases, ["COTA 12", "N3 26 Ø 8"])

    def test_traco_lido_como_letra_nao_gruda_no_texto(self):
        do_arquivo = [palavra("N14", 100, 200)]
        ruido = [palavra("--||R", 140, 180), palavra("1", 300, 300)]
        self.assertEqual([p.texto for p in texto.combinar(do_arquivo, ruido)], ["N14", "1"])


def montar(grupos, desenho, nome="301-EXEMPLO-PIL-R00.PDF", resumo=(), do_arquivo=True):
    """grupos: [(nome, [(pos, bitola, quant, unit, total)])]; desenho: [(texto, x, y, h)]."""
    ps = [palavra(t, x, y, h) for t, x, y, h in desenho]
    colunas = {"AÇO": 2000, "POS": 2050, "BIT": 2100, "QUANT": 2160, "UNIT": 2210, "TOTAL": 2270}
    ps += [palavra(t, x, 40) for t, x in colunas.items()]
    y = 60
    for nome_grupo, linhas in grupos:
        ps.append(palavra(nome_grupo, 2000, y))
        y += 12
        for linha in linhas:
            for t, x in zip(("50A",) + tuple(map(str, linha)), (2000, 2062, 2100, 2174, 2215, 2275)):
                ps.append(palavra(t, x, y))
            y += 10
    if resumo:
        ps.append(palavra("RESUMO AÇO", 2060, y + 20))
        for k, (bitola, metros, kg) in enumerate(resumo):
            for t, x in zip(("50A", str(bitola), str(metros), str(kg)), (2000, 2100, 2180, 2275)):
                ps.append(palavra(t, x, y + 40 + 10 * k))
    for p in ps:
        p.do_arquivo = do_arquivo
    return Folha(nome, 2384, 1684, ps)


class TestOutroEscritorio(unittest.TestCase):
    """Formatos vistos em pranchas de outro escritório (dados fictícios)."""

    def test_linha_de_comprimento_variavel_entra_no_resumo(self):
        f = montar([("L1", [(1, 10, 20, 350, 7000), (2, 10, 18, "-VAR-", 10656)])],
                   [("20 N1 Ø 10 C=350", 100, 200, 6), ("18 N2 Ø 10 C=VAR", 100, 260, 6)],
                   resumo=[(10, 177, 109)])
        achados = conferir(f)
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any(a.item == "CA-50A Ø10" and a.situacao == "conforme" for a in achados))

    def test_chamada_por_nervura(self):
        f = montar([("L1", [(44, 12.5, 25, 530, 13250)])],
                   [("16X1 N44 Ø 12.5 C/NERV C=530", 100, 200, 6), ("9X1 N44 Ø 12.5 C/NERV C=530", 100, 260, 6)])
        self.assertEqual([(c.pos, c.quant, c.comp) for c in aco.chamadas(f, aco.ler_quadro(f))],
                         [(44, 16, 530), (44, 9, 530)])

    def test_titulo_centrado_no_painel(self):
        # o detalhe da P3 começa à esquerda do título 'P3', mais perto do painel da P2
        f = montar([("P2", [(1, 16, 30, 674, 20220)]), ("P3", [(1, 8, 60, 484, 29040)])],
                   [("P2", 600, 100, 11), ("P3", 1300, 100, 11),
                    ("30 N1 Ø 16 C=674", 500, 300, 6), ("60 N1 Ø 8 C=484", 1080, 300, 6)])
        self.assertEqual(divergencias(conferir(f)), [])

    def test_nome_de_laje_nao_e_detalhe(self):
        f = montar([("ARM. PUNÇÃO P7", [(1, 10, 16, 138, 2208)]),
                    ("PAVIMENTO", [(2, 8, 12, 625, 7500), (3, 10, 67, 314, 21038)])],
                   [("ARM. PUNÇÃO - P7", 100, 1200, 11), ("16 N1 Ø 10 C=138", 120, 1300, 5),
                    ("L4", 400, 300, 8), ("h=12", 400, 310, 5),
                    ("12 N2 Ø 8 C=625", 420, 400, 5), ("67 N3 Ø 10 C=314", 600, 450, 5)])
        achados = conferir(f)
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any(a.item.startswith("3 posições conferem") for a in achados))

    def test_chamada_lida_em_parte_nos_tracos(self):
        desenho = [("P2", 100, 50, 11), ("2X36 N2 Ø 5 C=349", 100, 200, 6), ("2 17 N2 Ø 5", 100, 225, 6)]
        grupos = [("P2", [(2, 5, 106, 349, 36994)])]
        achados = conferir(montar(grupos, desenho, do_arquivo=False))
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any(a.item == "P2 N2" and a.situacao == "não verificável" for a in achados))
        # com camada de texto, a leitura é exata: falta de barras é divergência
        self.assertEqual([a.item for a in divergencias(conferir(montar(grupos, desenho)))], ["P2 N2"])

    def test_tipo_pelo_conteudo_do_carimbo(self):
        ps = [palavra("CONTEUDO", 2050, 1430, 6), palavra("ARMADURAS DOS PILARES", 2060, 1450, 8),
              palavra("ESCALA", 2300, 1640, 6), palavra("INDICADA", 2300, 1650, 6)]
        f = Folha("301-EXEMPLO-EST-EXE-PIL-R01.PDF", 2551, 1701, ps)
        self.assertEqual(documentos.tipo_da_prancha(f.nome, f), "armação")
        self.assertNotIn("Escala", [a.item for a in documentos.conferir(f) if a.situacao == "ausente"])


class TestFretagemETelas(unittest.TestCase):
    """Formatos vistos em pranchas de fretagem e de telas soldadas (dados fictícios)."""

    def test_repeticoes_do_titulo_do_desenho(self):
        # '(X3)' no quadro com o número não lido: vale 'REPETIÇÕES:(3x)' do título do detalhe
        f = montar([("FRETAGEM 02 - ERTICAIS (X", [(1, 12.5, 12, 122, 1464), (2, 10, 30, 78, 2340)])],
                   [("FRETAGEM 02", 100, 100, 11), ("ESCALA 1:12.5 - REPETIÇÕES:(3x)", 100, 113, 5),
                    ("2x2 N1 Ø 12.5 C=122", 120, 200, 5), ("10 N2 Ø 10 C/7 C=78", 400, 200, 5)])
        q = aco.ler_quadro(f)
        self.assertTrue(q.grupos[0].mult_ilegivel)
        self.assertEqual(q.grupos[0].nome, "FRETAGEM 02 - ERTICAIS")
        achados = conferir(f)
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any(a.item.startswith("2 posições conferem") for a in achados))

    def test_repeticoes_ilegiveis_sem_titulo_no_desenho(self):
        f = montar([("FRETAGEM 02 - ERTICAIS (X", [(2, 10, 30, 78, 2340)])],
                   [("FRETAGEM 02", 100, 100, 11), ("10 N2 Ø 10 C/7 C=78", 400, 200, 5)])
        achados = conferir(f)
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any("repetições não lido" in a.item for a in achados))

    def test_titulo_de_fileira_mais_baixa_encerra_o_detalhe(self):
        # chamada sob os cortes da V2 (fileira de baixo), à direita do título V1 (fileira de cima)
        f = montar([("V1", [(1, 10, 2, 300, 600)]), ("V2", [(1, 8, 26, 244, 6344)])],
                   [("V1", 1500, 100, 11), ("2 N1 Ø 10 C=300", 1520, 150, 5),
                    ("V2", 100, 500, 11), ("26 N1 Ø 8 C=244", 1550, 880, 5)])
        self.assertEqual(divergencias(conferir(f)), [])

    def test_bitola_sem_ponto_no_quadro(self):
        f = montar([("C1", [(1, 63, 10, 89, 890)])], [("C1", 100, 100, 11), ("10 N1 Ø 6.3 C=89", 100, 200, 5)],
                   resumo=[(6.3, 9, 2)])
        self.assertEqual(aco.ler_quadro(f).grupos[0].linhas[0].bitola, 6.3)
        self.assertEqual(divergencias(conferir(f)), [])

    def test_rotulos_de_cabo_colados(self):
        self.assertEqual([m.group(1, 2) for m in re.finditer(protensao.ROTULO_EM_PLANTA, "5XC65XC7")],
                         [("5", "6"), ("5", "7")])
        self.assertEqual([m.group(2) for m in re.finditer(protensao.ROTULO_EM_PLANTA, "2XC12(2X3)")], ["12"])

    def test_fretagem_na_serie_de_protensao_e_armacao(self):
        ps = [palavra("ASSUNTO:", 2050, 1430, 6), palavra("FRETAGENS ARM. PROTENSÃO VERTICAL", 2060, 1450, 8)]
        f = Folha("505-EXEMPLO-EST-EXE-PRT-GARAG-R01.PDF", 2551, 1701, ps)
        self.assertEqual(documentos.tipo_da_prancha(f.nome, f), "armação")

    def test_telas_soldadas_nao_exigem_quadro_de_barras(self):
        ps = [palavra("RELAÇÃO DAS TELAS", 2050, 100, 8), palavra("RESUMO DAS TELAS", 2050, 600, 8)]
        f = Folha("606-EXEMPLO-EST-EXE-LAJ-R01.PDF", 2551, 1701, ps)
        ausentes = [a.item for a in documentos.conferir(f) if a.situacao == "ausente"]
        self.assertNotIn("Quadro de aço", ausentes)
        self.assertNotIn("Resumo de aço", ausentes)


class TestCad(unittest.TestCase):
    def test_dxf_vira_palavras_na_posicao_da_folha(self):
        import tempfile
        import ezdxf
        doc = ezdxf.new()
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (118.9, 0), (118.9, 84.1), (0, 84.1)], close=True)
        msp.add_text("CLASSE DE CONCRETO", height=0.3).set_placement((100, 40))
        with tempfile.TemporaryDirectory() as pasta:
            doc.saveas(f"{pasta}/p.dxf")
            largura, altura, palavras, svg = cad.abrir(f"{pasta}/p.dxf")
        self.assertEqual((round(largura), round(altura)), (3370, 2384))
        classe = next(p for p in palavras if p.texto == "CLASSE")
        self.assertAlmostEqual(classe.x0, 100 * 72 / 2.54, delta=1)
        self.assertAlmostEqual(classe.y1, (84.1 - 40) * 72 / 2.54, delta=4)
        self.assertIn("CLASSE DE CONCRETO</text>", svg)

    def test_tipo_de_arquivo_vem_do_conteudo(self):
        self.assertEqual(analise.extensao(b"AC1018..."), ".dwg")
        self.assertRaises(ValueError, analise.extensao, b"qualquer coisa")


class TestProtensao(unittest.TestCase):
    def test_planta_com_quantidade_diferente_do_quadro(self):
        ps = [palavra("C1 2 Ø 12.7 3 10.0 60.0 6 6", 100, 100), palavra("RESUMO DE PROTENSAO", 100, 200),
              palavra("2 Ø 12.7 60.0 0.890 53 55 6 6", 100, 230), palavra("2XC1 (2X2Ø)", 900, 300)]
        dados = {}
        achados = protensao.conferir(Folha("525-EXEMPLO-PRT-R00.PDF", 3370, 2384, ps), dados)
        self.assertEqual([a.item for a in divergencias(achados)], ["C1: planta × quadro"])
        linha, = dados["cabos_lista"]
        self.assertEqual((linha["cabo"], linha["quantidade_planta"], linha["quantidade"], linha["situacao"]),
                         ("C1", 2, 3, "divergente"))


    def test_linha_do_quadro_nao_lida_nao_vira_cabo_da_planta(self):
        # 'C2' na coluna dos nomes, numa linha que não foi lida, não é rótulo de cabo na planta
        ps = [palavra("C2", 100, 100, 8), palavra("C3", 130, 100, 8), palavra("C1 2 Ø 12.7 3 10.0 60.0 6 6", 100, 300),
              palavra("RESUMO DE PROTENSAO", 100, 400), palavra("2 Ø 12.7 60.0 0.890 53 55 6 6", 100, 430),
              palavra("C1", 900, 300, 9)] + [palavra("NOTA", 900, 400 + 10 * i) for i in range(6)]
        achados = protensao.conferir(Folha("525-EXEMPLO-PRT-R00.PDF", 3370, 2384, ps))
        self.assertFalse([a.item for a in achados if "falta no quadro" in a.item])
        self.assertNotIn("Cabos do quadro não localizados na planta", [a.item for a in achados])

class TestDocumentacao(unittest.TestCase):
    def test_item_obrigatorio_ausente(self):
        folha = Folha("118-EXEMPLO-FORMA-R01.PDF", 3370, 2384, [palavra("CLIENTE:", 3000, 2000)])
        ausentes = {a.item for a in documentos.conferir(folha) if a.situacao == "ausente"}
        self.assertIn("Quadro de revisões (descrição)", ausentes)
        self.assertNotIn("Cliente", ausentes)

    def test_lista_de_normas_com_acento_nao_lido(self):
        folha = Folha("118-EXEMPLO-FORMA-R01.PDF", 3370, 2384, [palavra("NORMAS T CNICAS DE REFERENCIA", 100, 100)])
        ausentes = {a.item for a in documentos.conferir(folha) if a.situacao == "ausente"}
        self.assertNotIn("Lista de normas técnicas de referência", ausentes)

    def test_rotulo_cruzado_por_cota_nao_e_descartado(self):
        cota = Palavra("115", 100, 100, 108, 140, True)
        rotulo = Palavra("REALIZACAO", 90, 110, 160, 118)
        self.assertEqual(len(texto.combinar([cota], [rotulo])), 2)
        self.assertEqual(len(texto.combinar([rotulo], [rotulo])), 1)

    def test_chamada_com_posicao_antes_da_quantidade(self):
        frase = "N3 2x26 Ø 8 C=219"
        m = aco.CHAMADA_POS.search(frase)
        self.assertEqual(m.groups(), ("3", "2", "26", "8", "219"))

    def test_corte_de_fck_diferente_do_quadro(self):
        w = lambda t, x, y, h=10: Palavra(t, x, y, x + 8 * len(t), y + h)
        palavras = [w("6o AO 9o", 100, 100), w("(PILARES: Fck=65)", 100, 111),
                    w("| PILARES |", 850, 190), w("C60", 860, 210), w("A/C=0.50", 940, 210), w("6º AO 15º PAV.TIPO", 830, 222, 6)]
        achados = concreto.conferir(Folha("100-X-FOR-R00.PDF", 1000, 1000, palavras))
        self.assertEqual([(a.situacao, a.detalhe) for a in achados],
                         [("divergente", "quadro de especificação C60; corte esquemático fck=65")])

    def test_recreativa_nao_e_registro_crea(self):
        folha = Folha("100-X-FOR-R00.PDF", 1000, 1000, [palavra("QUADRA RECREATIVA", 100, 100)])
        ausentes = {a.item for a in documentos.conferir(folha) if a.situacao == "ausente"}
        self.assertIn("Registro profissional (RNP/CREA)", ausentes)

    def test_prancha_de_detalhes_genericos_de_protensao(self):
        folha = Folha("701-X-PRO_DET-R00.PDF", 1000, 1000,
                      [palavra("DETALHE GENERICO DAS ANCORAGENS", 100, 100),
                       palavra("A FORCA DE PROTENSAO", 100, 200), palavra("fckj > 35", 100, 300)])
        ausentes = {a.item for a in documentos.conferir(folha) if a.situacao == "ausente"}
        self.assertNotIn("Quadro de cabos", ausentes)
        self.assertEqual(documentos.gerais_presentes(folha), ["Força de protensão"])

    def test_informacao_geral_basta_em_uma_prancha(self):
        prancha = lambda nome, gerais: {"nome": nome, "gerais": gerais, "valores": {}, "achados": []}
        saida = analise.comparar_conjunto([prancha("a", ["Cargas adotadas"]), prancha("b", [])])
        faltam = next(a for a in saida if a["situacao"] == "ausente")["detalhe"]
        self.assertNotIn("Cargas adotadas", faltam)
        self.assertIn("Contraflechas", faltam)

    def test_erro_de_modelo_de_carimbo_vira_um_item_do_conjunto(self):
        tipo = {"a": "armação", "b": "fôrma", "c": "armação", "d": "armação"}
        def prancha(nome, pendencias):
            return {"nome": nome, "gerais": [], "valores": {}, "pendencias_doc": pendencias}
        sem_crea = lambda n: ["Registro profissional (RNP/CREA)", f"não localizado na prancha de {tipo[n]}", "ausente"]
        pracha = ["Erro de digitação no carimbo", "escrito “PRACHA” em vez de “PRANCHA”", "ausente"]
        rs = [prancha(n, [sem_crea(n), pracha]) for n in "abc"] + [prancha("d", [["Data", "x", "ausente"]])]
        grupos = [g for g in analise.comparar_conjunto(rs) if "agrupa" in g]
        crea = next(g for g in grupos if g["item"].startswith("Registro"))
        # tipos de prancha diferentes no detalhe contam como o mesmo problema
        self.assertEqual(crea["item"], "Registro profissional (RNP/CREA): em 3 de 4 pranchas")
        self.assertIn("não ocorre em d", crea["detalhe"])
        self.assertEqual(len(crea["agrupa"]["pares"]), 2)
        self.assertEqual(len(grupos), 2)   # o item da prancha d, sozinho, fica na prancha
        # com mais de 10 pranchas fora do grupo, o item diz onde o problema está
        muitas = [prancha(f"{i:03d}-X-ARM-R00.PDF", [pracha]) for i in range(1, 15)] + \
                 [prancha(f"{i:03d}-X-ARM-R00.PDF", []) for i in range(15, 26)]
        g = next(g for g in analise.comparar_conjunto(muitas) if "agrupa" in g)
        self.assertIn("não ocorre em 11 pranchas; ocorre em 1, 2, 3", g["detalhe"])
        self.assertTrue(g["detalhe"].endswith(", 14"))
        # em menos da metade do conjunto, ou em menos de 3 pranchas, nada se agrupa
        self.assertFalse([g for g in analise.comparar_conjunto(rs[:2]) if "agrupa" in g])

    def test_revisao_do_arquivo_diferente_do_carimbo(self):
        folha = Folha("118-EXEMPLO-FORMA-R02.PDF", 3370, 2384,
                      [palavra("R01", 2900, 1900), palavra("10/01/2026", 2990, 1900)])
        itens = {a.item for a in divergencias(documentos.conferir(folha))}
        self.assertIn("Revisão do arquivo × quadro de revisões", itens)


class TestLinhaNaoLida(unittest.TestCase):
    """Falha de leitura no quadro não pode virar 'divergente'."""

    def folha(self, linha=("50A", "2", "10", "", "200", "800"), resumo_m="78", kg="48", chamada="4 N2 Ø 10 C=200"):
        ps = [p for p in folha_de_armacao().palavras if p.texto not in ("70", "43") and not p.texto.startswith("PESO")]
        ps += [palavra(resumo_m, 2180, 150), palavra(kg, 2275, 150), palavra(f"PESO TOTAL 50A = {kg} KGF", 2000, 170)]
        ps += [palavra(t, x, 95) for t, x in zip(linha, (2000, 2062, 2100, 2174, 2215, 2275)) if t]
        return Folha("310-EXEMPLO-ARM-R00.PDF", 2384, 1684, ps + [palavra(chamada, 100, 230)])

    def situacoes(self, folha):
        return {a.item: a.situacao for a in conferir(folha)}

    def test_linha_sem_quantidade(self):
        s = self.situacoes(self.folha())
        self.assertEqual(s["CA-50A Ø10"], "não verificável")
        self.assertEqual(s["P101 N2: linha do quadro não lida"], "não verificável")
        self.assertNotIn("divergente", s.values())

    def test_linha_sem_o_tipo_do_aco(self):
        s = self.situacoes(self.folha(("", "2", "10", "4", "200", "800")))
        self.assertEqual(s["Linha não lida por completo"], "não verificável")
        self.assertNotIn("divergente", s.values())

    def test_linha_nao_lida_nao_esconde_erro_de_outra_coisa(self):
        # a linha não lida é Ø 8 e N2: não explica soma a menos no Ø 10 nem o N3 do desenho
        s = self.situacoes(self.folha(("50A", "2", "8", "", "200", "800"), chamada="4 N3 Ø 10 C=200"))
        self.assertEqual(s["CA-50A Ø10"], "divergente")
        self.assertEqual(s["P101 N3 está no desenho e falta no quadro"], "divergente")
        # soma a mais também não se explica por linha que falta
        self.assertEqual(self.situacoes(self.folha(resumo_m="60", kg="37"))["CA-50A Ø10"], "divergente")

    def test_linha_do_resumo_nao_lida(self):
        ps = [p for p in folha_de_armacao().palavras if p.texto != "70"]
        s = self.situacoes(Folha("310-EXEMPLO-ARM-R00.PDF", 2384, 1684, ps))
        self.assertEqual(s, {k: v for k, v in s.items() if v != "divergente"})

    def protensao(self, c2, extras=()):
        ps = [palavra("C1 2 Ø 12.7 3 10.0 60.0 6 6", 100, 100), palavra(c2, 100, 112),
              palavra("RESUMO DE PROTENSAO", 100, 200), palavra("2 Ø 12.7 100.0 0.890 89 93 10 10", 100, 230),
              palavra("3XC1 (3X2Ø)", 900, 300), palavra("2XC2 (2X2Ø)", 900, 400), *extras]
        return {a.item: a.situacao for a in protensao.conferir(Folha("525-EXEMPLO-PRT-R00.PDF", 3370, 2384, ps))}

    def test_cabo_nao_lido(self):
        s = self.protensao("C2 2 Ø 12.7 ? 10.0 40.0 4 4")
        self.assertEqual(s["Resumo de protensão 2 Ø12.7"], "não verificável")
        self.assertNotIn("divergente", s.values())

    def test_classe_de_concreto_nao_e_cabo_nao_lido(self):
        s = self.protensao("C40 A/C = 0.45 ECI = 32 GPA 28 DIAS")
        self.assertEqual(s["Resumo de protensão 2 Ø12.7"], "divergente")
        self.assertEqual(s["C2 está na planta e falta no quadro"], "divergente")


class TestBitolaEComprimento(unittest.TestCase):
    def test_ca60_de_4_2(self):
        troca = {"20 N1 Ø 10 C=350": "20 N1 Ø 4.2 C=350", "10": "4.2", "50A": "60A", "43": "8",
                 "PESO TOTAL 50A = 43 KGF": "PESO TOTAL 60A = 8 KGF"}
        ps = [palavra(troca.get(p.texto, p.texto), p.x0, p.y0, p.h) for p in folha_de_armacao().palavras]
        achados = conferir(Folha("310-EXEMPLO-ARM-R00.PDF", 2384, 1684, ps))
        self.assertEqual({a.situacao for a in achados}, {"conforme"})
        # sem o 'Ø', '42' continua sendo parte do número da posição
        self.assertIsNone(aco.CHAMADA.search("20N142C=350"))

    def com_chamadas(self, *textos):
        ps = [p for p in folha_de_armacao().palavras if "C=350" not in p.texto]
        return conferir(Folha("310-EXEMPLO-ARM-R00.PDF", 2384, 1684,
                              ps + [palavra(t, 100, 200 + 30 * i) for i, t in enumerate(textos)]))

    def test_um_centimetro_a_menos_diverge(self):
        a, = divergencias(self.com_chamadas("20 N1 Ø 10 C=349"))
        self.assertIn("349 cm, no quadro 350 cm", a.detalhe)

    def test_media_dos_trechos_confere_e_e_informada(self):
        achados = self.com_chamadas("10 N1 Ø 10 C=340", "10 N1 Ø 10 C=360")
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any("comprimento médio" in a.detalhe and "340/360" in a.detalhe for a in achados))


def pdf(paginas):
    """PDF mínimo com os traços de cada Pagina."""
    n, objetos = len(paginas), []
    objetos.append(b"<</Type/Catalog/Pages 2 0 R>>")
    objetos.append(f"<</Type/Pages/Count {n}/Kids[{' '.join(f'{3 + 2 * i} 0 R' for i in range(n))}]>>".encode())
    for i, p in enumerate(paginas):
        tracos = "0.24 w\n" + "".join("{:.3f} {:.3f} m {:.3f} {:.3f} l S\n".format(a[0], 800 - a[1], b[0], 800 - b[1])
                                      for a, b in (t["pts"] for t in p.lines))
        objetos.append(f"<</Type/Page/Parent 2 0 R/MediaBox[0 0 1200 800]/Resources<<>>/Contents {4 + 2 * i} 0 R>>".encode())
        objetos.append(f"<</Length {len(tracos)}>>stream\n{tracos}\nendstream".encode())
    corpo, inicio = b"%PDF-1.4\n", []
    for i, o in enumerate(objetos, 1):
        inicio.append(len(corpo))
        corpo += f"{i} 0 obj".encode() + o + b"\nendobj\n"
    xref = len(corpo)
    corpo += f"xref\n0 {len(objetos) + 1}\n0000000000 65535 f \n".encode()
    corpo += b"".join(f"{i:010d} 00000 n \n".encode() for i in inicio)
    return corpo + f"trailer<</Size {len(objetos) + 1}/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF".encode()


def prancha_desenhada(quant):
    p = Pagina()
    for i in range(60):
        p.escrever("N0TA", 20 + 60 * (i % 10), 500 + 20 * (i // 10))
    p.escrever("P101", 20, 40, 17)
    p.escrever(f"{quant} N1 Ø 10 C=350", 20, 120)
    return p


class TestVariasPaginas(unittest.TestCase):
    def test_cada_pagina_e_uma_prancha(self):
        with tempfile.TemporaryDirectory() as pasta:
            caminho = Path(pasta) / "310-EXEMPLO-ARM-R00.pdf"
            caminho.write_bytes(pdf([prancha_desenhada(20), Pagina(), prancha_desenhada(18)]))
            self.assertEqual(analise.paginas(caminho), 3)
            r = analise.analisar(caminho, None, 3, 3)
            self.assertEqual(r["nome"], "310-EXEMPLO-ARM-R00.pdf (pág. 3)")
            self.assertEqual(r["tipo"], "armação")
            with self.assertRaises(ValueError):   # página em branco
                analise.analisar(caminho, None, 2, 3)
            self.assertEqual(analise.analisar(caminho)["nome"], "310-EXEMPLO-ARM-R00.pdf")
            self.assertIn("18", " ".join(p.texto for p in texto.abrir(caminho, 3)[2]))

    def test_numero_e_revisao_do_arquivo_valem_so_na_primeira(self):
        ps = [palavra("R01", 2900, 1900), palavra("10/01/2026", 2990, 1900), palavra("119", 3200, 2300, 20)]
        for pagina, esperado in ((1, 2), (2, 0)):
            itens = [a.item for a in documentos.conferir(Folha("118-EXEMPLO-FORMA-R02.PDF", 3370, 2384, ps, pagina))]
            self.assertEqual(sum("arquivo" in i for i in itens), esperado, itens)


@unittest.skipUnless(shutil.which("node"), "precisa do Node.js")
class TestRevisoes(unittest.TestCase):
    def test_marcacao_nao_passa_para_outro_apontamento(self):
        codigo = """
import assert from "node:assert";
import { readFileSync } from "node:fs";
const { criarRevisoes, curto } = await import("data:text/javascript," + encodeURIComponent(readFileSync(process.argv[2], "utf8")));
const disco = { "revisoes-pranchas": JSON.stringify({ "b.pdf|Concreto|fck": { estado: "falso" } }) };
const r = criarRevisoes({ getItem: k => disco[k] ?? null, setItem: (k, v) => { disco[k] = v; } });
const a = (detalhe, item = "Detalhe sem grupo") => ({ grupo: "Desenho", item, detalhe });
const [v1, v2, v2b] = r.numerar([a("V1"), a("V2"), a("V2")]);
r.gravar("a.pdf", v1, { estado: "falso" });
assert.equal(r.ver("a.pdf", v1).estado, "falso");
assert.equal(r.ver("a.pdf", v2), undefined);
assert.equal(r.anterior("a.pdf", v2, [v1, v2, v2b]), undefined);
r.gravar("a.pdf", v2, { estado: "confirmado" });
assert.equal(r.ver("a.pdf", v2b), undefined);
// reenvio com outros valores: a marcação não vale, só é lembrada
const [novo] = r.numerar([a("V3")]);
assert.equal(r.ver("a.pdf", novo), undefined);
assert.equal(r.anterior("a.pdf", novo, [novo]).estado, "confirmado");
// gravação da versão antiga do app
const fck = { grupo: "Concreto", item: "fck", detalhe: "30 x 40", vez: 1 };
assert.equal(r.ver("b.pdf", fck), undefined);
assert.equal(r.anterior("b.pdf", fck, [fck]).estado, "falso");
r.gravar("a.pdf", v1, { estado: undefined });
assert.equal(r.ver("a.pdf", v1), undefined);
assert.equal(curto("725-X-R00.pdf (pág. 2)"), "725 (pág. 2)");
assert.equal(curto("725-X-R00.pdf"), "725");
"""
        modulo = Path(aco.__file__).parent / "web" / "revisoes.js"
        with tempfile.TemporaryDirectory() as pasta:
            teste = Path(pasta) / "t.mjs"
            teste.write_text(codigo, encoding="utf-8")
            r = subprocess.run(["node", str(teste), str(modulo)], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
