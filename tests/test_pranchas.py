"""Testes com dados fictícios: nenhuma prancha de cliente entra no repositório."""
import json
import unittest
from pathlib import Path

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

    def test_posicao_que_nao_aparece_no_detalhe(self):
        chamadas = [palavra("N1 20 Ø 10 C=350", 100, 200)]
        achados = aco.conferir_desenho(self.folha(chamadas), aco.ler_quadro(self.folha(chamadas)))
        self.assertEqual([a.item for a in divergencias(achados)], ["V1 N2 está no quadro e falta no desenho"])
        # lido dos traços, a falta pode ser falha de leitura: fica para conferir à mão
        f = self.folha([palavra("N1 20 Ø 10 C=350", 100, 200)], do_arquivo=False)
        achados = aco.conferir_desenho(f, aco.ler_quadro(f))
        self.assertEqual(divergencias(achados), [])
        self.assertTrue(any(a.item == "V1 N2" and a.situacao == "não verificável" for a in achados))

    def test_traco_lido_como_letra_nao_gruda_no_texto(self):
        do_arquivo = [palavra("N14", 100, 200)]
        ruido = [palavra("--||R", 140, 180), palavra("1", 300, 300)]
        self.assertEqual([p.texto for p in texto.combinar(do_arquivo, ruido)], ["N14", "1"])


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

    def test_revisao_do_arquivo_diferente_do_carimbo(self):
        folha = Folha("118-EXEMPLO-FORMA-R02.PDF", 3370, 2384,
                      [palavra("R01", 2900, 1900), palavra("10/01/2026", 2990, 1900)])
        itens = {a.item for a in divergencias(documentos.conferir(folha))}
        self.assertIn("Revisão do arquivo × quadro de revisões", itens)


if __name__ == "__main__":
    unittest.main()
