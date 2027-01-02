# Projeto-Estrutural — conferência de documentação de pranchas

Confere a **documentação** de pranchas de estruturas de concreto plotadas em PDF pelo TQS:
se as informações obrigatórias estão presentes e se os quadros de quantitativos batem com o desenho.
**Não avalia dimensionamento, armadura adotada nem solução estrutural.**

> Os resultados são estimativas técnicas e exigem revisão humana antes de qualquer uso em obra.

## Como usar

Requer Python 3.10 ou mais novo.

```bash
pip install -r requirements.txt
```

```bash
python -m pranchas.servidor
```

Abra <http://127.0.0.1:8000>, clique em **Abrir PDFs** e selecione as pranchas. Pelo terminal:

```bash
python -m pranchas prancha1.pdf prancha2.pdf
```

Tudo roda na própria máquina. Nenhuma prancha é enviada a serviços externos nem gravada pelo app.

## Versão online (GitHub Pages)

O mesmo motor roda dentro do navegador (Pyodide): as pranchas não são enviadas a nenhum servidor.
A publicação é feita pelo fluxo `.github/workflows/pages.yml` a cada envio para a `main`.
Uma vez só, em **Settings → Pages → Build and deployment**, escolha **GitHub Actions** como origem.

Para montar e testar o site na sua máquina:

```bash
python -m pranchas.site _site
```

```bash
python -m http.server -d _site 8080
```

A versão online baixa o Pyodide, o pdf.js e o jsPDF de `cdn.jsdelivr.net`.

A aba **Quantitativos** reúne as tabelas desenho × quadro, cabo a cabo (planta × quadro), quadro × resumo
de aço e cabos × resumo de protensão de todas as pranchas enviadas. Elas também saem no CSV.

Quando a mesma posição aparece em várias chamadas (pilar repetido em pavimentos, viga com trechos), o app
soma todas antes de comparar com o quadro, e o apontamento mostra a conta, do pavimento de baixo para o de
cima: "11×30 (junto a SUBSOLO 3) + 10×20 (junto a SUBSOLO 2) = 530, no quadro 730". O pavimento é o nome
de nível escrito mais perto da chamada e só aparece quando distingue as parcelas.

Ao clicar num apontamento do desenho × quadro, a vista vai a um lado da comparação e um painel mostra o
outro: a linha do quadro e o detalhe do desenho onde a posição deveria estar, ou a chamada do desenho e
a linha do quadro. Clicar no painel troca os dois. No relatório PDF, os dois recortes saem lado a lado.

Cada apontamento pode ser marcado como erro confirmado, alarme falso ou corrigido, com uma observação
(guardada no navegador). A marcação vale para aqueles valores: se a prancha for reenviada e os valores
mudarem, o apontamento volta a ficar pendente e a marcação anterior aparece só como lembrete. O botão **Relatório PDF** monta, no próprio navegador, um PDF com o resumo por
prancha, as tabelas de quantitativos, a comparação entre pranchas e cada divergência ou ausência de
informação com um recorte da prancha marcado e o estado da revisão. Os marcados como alarme falso
aparecem numa lista à parte.

## O que é conferido

| Disciplina / bloco | Conferência |
|---|---|
| Documentação | carimbo, revisões (arquivo × quadro × carimbo), número da folha, fck, a/c, CAA, módulo, normas, cobrimentos, pinos de dobramento e itens por tipo de prancha |
| Quadro de aço | quantidade × comprimento unitário = total; repetições; títulos de grupo repetidos ou trocados |
| Resumo de aço | soma por aço e bitola, peso pela massa linear (NBR 7480) e peso total |
| Desenho × quadro | posição, bitola, quantidade e comprimento de cada chamada `N` |
| Protensão | comprimentos e ancoragens do quadro de cabos, resumo, e cabos da planta × quadro |
| Entre pranchas | fck, a/c, CAA, módulo e edições das normas citadas |

Cada item sai como **conforme**, **divergente**, **ausente** ou **não verificável**.
**Divergente** é só valor que não bate (armadura, cabos, resumos e concreto). Erros de digitação, falta
de registro profissional e outros problemas de carimbo contam como **ausência de informação**.
"Não verificável" significa que o leitor não conseguiu comparar — confira manualmente. É o que sai também
quando uma linha do quadro ou do resumo não foi lida e a falta dela pode explicar a diferença.

O comprimento de cada posição tem de ser igual ao do quadro, sem tolerância. Só quando a posição tem trechos
de comprimentos diferentes vale a média (até 1 cm de arredondamento), e o resultado lista essas posições.

## Concreto e conjunto

- fck dos pilares no corte esquemático × quadro de especificação, pavimento a pavimento.
- Quadros de concreto e endereço do projetista iguais em todas as pranchas enviadas.
- Informações gerais (fck, a/c, agressividade, módulo, normas, cobrimentos etc.) bastam em uma
  prancha do conjunto. Envie todas juntas.
- O mesmo problema de documentação em pelo menos 3 pranchas e na metade do conjunto ou mais (registro
  profissional ausente, "Nº PRACHA" no carimbo) vem do modelo de carimbo: vira um item só na visão
  geral, com as pranchas onde ele não ocorre, e sai da lista de cada prancha.

## Limitações

- Num PDF com várias páginas, cada página é conferida como uma prancha ("arquivo.pdf (pág. 2)"). Da segunda
  em diante, o número e a revisão do nome do arquivo não são comparados com o carimbo.
- PDF vetorial, DWG ou DXF do TQS. Prancha escaneada ou de outro software não é lida.
- DWG e DXF precisam ter a folha montada no espaço do modelo, em escala de papel. No computador, o
  DWG exige o LibreDWG (`dwg2dxf`); no site, a conversão usa `@mlightcad/libredwg-web` (GPL-3.0),
  baixado de `cdn.jsdelivr.net`. A leitura de DWG foi
  comparada com a do PDF em cinco pranchas (022, 105, 322, 701 e 714), com os mesmos resultados.
- Usa o texto do PDF quando ele existe. O que foi plotado como traços é reconhecido pelo formato
  (`pranchas/glifos.json`). Uma linha de desenho
  encostada num número pode impedir a leitura. Todo "divergente" deve ser confirmado na prancha.
- Nos traços, as minúsculas são lidas como a maiúscula de mesmo formato ("Arm. positivas" sai
  "ARM. POSITIVAS"). O "l" sai como "I" e algumas letras raras ainda não estão no dicionário; um nome de
  grupo que fique ilegível aparece como "Grupo N do quadro", e cada chamada vai para o grupo que tem a
  mesma posição, bitola e comprimento.
- Texto inclinado plotado em traços só é lido quando é uma chamada de armadura completa escrita ao
  longo de uma barra inclinada ("13 N5 Ø 16 C=345"). Outros textos inclinados não são lidos.
- Chamada agrupada de escada ("14 N4 N5 N10 C/10") confere só a quantidade de cada posição: ela não
  traz bitola nem comprimento. Quando a posição tem também uma chamada completa, vale a completa.
- Em prancha lida só pelos traços, a quantidade que fica abaixo do quadro sai como "não verificável"
  quando há uma chamada da mesma posição lida só em parte (o "x" miúdo de "2x17", por exemplo).
- Linhas de comprimento variável ("-VAR-") entram só na soma do resumo.
- Repetições de detalhe: vale o multiplicador do quadro ("(X3)"), que pode somar pavimentos. Se ele não
  existir ou o número não for lido, vale o "REPETIÇÕES:(3x)" do título do detalhe; sem nenhum dos dois, o
  grupo sai como "não verificável".
- Relação de telas soldadas não é conferida com o desenho: a prancha recebe um aviso para conferência à mão.
- Volume de concreto e área de fôrmas não são conferidos: as pranchas usadas como referência não
  trazem esse quadro.
- O tipo da prancha vem do nome do arquivo (`FORMA`, `FOR_`, `ARM`, `VIG`, `LAJ`, `ESC_`, `PRT`, `PRO_`)
  ou, se o nome não disser, do campo de conteúdo do carimbo. Prancha `PRT` de fretagem, sem quadro de
  cabos, é tratada como armação.
- Ajustado com 39 pranchas de quatro conjuntos de três escritórios. Outros padrões de carimbo ou de quadro
  podem exigir ajustes.

## Testes

```bash
python -m unittest discover -s tests
```

Os testes usam dados fictícios. Não inclua pranchas de clientes no repositório (`.gitignore` bloqueia PDFs).
