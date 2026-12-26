from dataclasses import asdict, dataclass

CONFORME, DIVERGENTE, AUSENTE, NAO_VERIFICAVEL = "conforme", "divergente", "ausente", "não verificável"


@dataclass
class Achado:
    grupo: str       # Documentação, Quadro de aço, Resumo de aço, Desenho x quadro, Protensão
    situacao: str
    item: str
    detalhe: str = ""
    caixa: tuple = None   # (x0, y0, x1, y1) em pontos da página
    outra_caixa: tuple = None   # o outro lado da comparação: o detalhe do desenho ou a linha do quadro
    outra_legenda: str = ""

    def dicio(self):
        return asdict(self)


def caixa(*palavras):
    return (round(min(p.x0 for p in palavras), 1), round(min(p.y0 for p in palavras), 1),
            round(max(p.x1 for p in palavras), 1), round(max(p.y1 for p in palavras), 1))
