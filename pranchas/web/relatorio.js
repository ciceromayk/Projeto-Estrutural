// relatório em PDF montado no navegador (jsPDF): nada sai do computador
const JSPDF = "https://cdn.jsdelivr.net/npm/jspdf@4.2.1/+esm";
const AVISO = "Estimativas técnicas de conferência documental. Não avaliam a solução estrutural e exigem " +
  "revisão humana antes de qualquer uso em obra.";
const CORES = { "divergente": [176, 32, 32], "ausente": [166, 98, 0], "não verificável": [90, 90, 110],
                "conforme": [30, 120, 60] };
const TITULOS = { "divergente": "Divergências", "ausente": "Ausência de informação",
                  "não verificável": "Conferir à mão" };

// as fontes-padrão do PDF só têm o alfabeto latino (WinAnsi): troca o que ficaria como '?'
const latino = t => String(t ?? "").replace(/≠/g, "<>").replace(/[→⇒]/g, "->").replace(/−/g, "-")
  .replace(/≥/g, ">=").replace(/≤/g, "<=").replace(/[^\x00-\xff\u0152\u0153\u0160\u0161\u0178\u017d\u017e\u0192\u02c6\u02dc\u2013\u2014\u2018-\u201a\u201c-\u201e\u2020-\u2022\u2026\u2030\u2039\u203a\u20ac\u2122]/g, "?");

// '725-IDGP-EST-…' vira '725' nas tabelas; o nome inteiro está no resumo por prancha
const curto = nome => /^\d{3}-/.test(nome) ? nome.split("-")[0] : nome;

async function carregar(src) {
  const img = new Image();
  img.src = src;
  await img.decode();
  return img;
}

// recorte da prancha em volta do apontamento, com a caixa marcada em vermelho
function recorte(img, r, caixa, largura = 900, altura = 360) {
  const k = img.naturalWidth / r.largura;
  const [x0, y0, x1, y1] = caixa.map(v => v * k);
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  // pelo menos a caixa com folga; no mínimo uma região legível de 300 pt de largura
  const escala = Math.max((x1 - x0 + 80 * k) / largura, (y1 - y0 + 60 * k) / altura, 300 * k / largura);
  const w = largura * escala, h = altura * escala;
  const tela = document.createElement("canvas");
  tela.width = largura;
  tela.height = altura;
  const g = tela.getContext("2d");
  g.fillStyle = "#fff";
  g.fillRect(0, 0, largura, altura);
  g.drawImage(img, cx - w / 2, cy - h / 2, w, h, 0, 0, largura, altura);
  g.strokeStyle = "#d00";
  g.lineWidth = 3;
  g.strokeRect((x0 - (cx - w / 2)) / escala - 5, (y0 - (cy - h / 2)) / escala - 5,
               (x1 - x0) / escala + 10, (y1 - y0) / escala + 10);
  return tela.toDataURL("image/jpeg", 0.85);
}

export async function gerarPdf({ relatorios, conjunto, tabelas, revisao, rotulos, avisar = () => {} }) {
  avisar("carregando o gerador de PDF");
  const { jsPDF } = await import(JSPDF);
  const doc = new jsPDF({ unit: "mm", format: "a4" });
  const M = 15, L = 210 - 2 * M, ALTURA = 297;
  let y = M;
  const fonte = (tam, estilo = "normal", cor = [20, 20, 20]) => {
    doc.setFont("helvetica", estilo);
    doc.setFontSize(tam);
    doc.setTextColor(...cor);
  };
  const espaco = h => { if (y + h > ALTURA - M - 8) { doc.addPage(); y = M; } };
  const texto = (t, tam = 9, estilo = "normal", cor, recuo = 0) => {
    fonte(tam, estilo, cor);
    const linhas = doc.splitTextToSize(latino(t), L - recuo);
    const h = linhas.length * tam * 0.42;
    espaco(h);
    doc.text(linhas, M + recuo, y + tam * 0.35);
    y += h + 1;
  };
  const tabela = (colunas, linhas, larguras) => {
    const total = larguras.reduce((a, b) => a + b, 0), xs = [];
    let x = M;
    larguras.forEach(w => { xs.push(x); x += w / total * L; });
    const ws = larguras.map(w => w / total * L);
    const linha = (celulas, negrito, cor) => {
      const corDe = k => (Array.isArray(cor?.[0]) ? cor[k] : cor) ?? [20, 20, 20];
      fonte(7.5, negrito ? "bold" : "normal");
      const partes = celulas.map((c, k) => doc.splitTextToSize(latino(c), ws[k] - 2));
      const h = Math.max(...partes.map(p => p.length)) * 3.2 + 1.6;
      espaco(h);
      partes.forEach((p, k) => {
        fonte(7.5, negrito ? "bold" : "normal", corDe(k));
        doc.text(p, xs[k] + 1, y + 3);
      });
      doc.setDrawColor(210);
      doc.line(M, y + h, M + L, y + h);
      y += h;
    };
    linha(colunas, true);
    linhas.forEach(l => linha(l.celulas, false, l.cor));
    y += 3;
  };

  // capa
  fonte(16, "bold");
  doc.text("Conferência de pranchas estruturais", M, y + 6);
  y += 11;
  texto(`Relatório gerado em ${new Date().toLocaleString("pt-BR")} · ${relatorios.length} prancha(s)`, 9, "normal", [90, 90, 90]);
  y += 1;
  doc.setFillColor(255, 244, 214);
  fonte(9, "bold", [110, 70, 0]);
  const aviso = doc.splitTextToSize(latino(AVISO), L - 6);
  doc.rect(M, y, L, aviso.length * 3.8 + 4, "F");
  doc.text(aviso, M + 3, y + 5);
  y += aviso.length * 3.8 + 8;

  texto("Resumo por prancha", 12, "bold");
  const conta = (r, s) => r.achados.filter(a => a.situacao === s).length;
  tabela(["Prancha", "Tipo", "Divergências", "Ausência de informação", "Conferir à mão", "Revisados"],
    relatorios.map(r => {
      const abertos = r.achados.filter(a => a.situacao !== "conforme");
      const feitos = abertos.filter(a => revisao(r.nome, a)?.estado).length;
      return { celulas: [r.nome, r.tipo ?? "—", conta(r, "divergente"), conta(r, "ausente"),
                         conta(r, "não verificável"), abertos.length ? `${feitos} de ${abertos.length}` : "—"],
               cor: conta(r, "divergente") ? [[20, 20, 20], [20, 20, 20], CORES.divergente] : undefined };
    }), [62, 18, 18, 22, 18, 16]);
  texto("Divergência: valor que não bate entre desenho, quadro e resumo. Ausência de informação: item " +
        "obrigatório não encontrado, erro de digitação ou registro profissional ausente. Conferir à mão: " +
        "trecho que o app não conseguiu ler com segurança.", 8, "normal", [90, 90, 90]);

  // quantitativos
  y += 2;
  texto("Quantitativos conferidos", 12, "bold");
  for (const t of tabelas) {
    if (!t.linhas.length) continue;
    texto(t.titulo, 9.5, "bold");
    const resultado = l => l.rotulo ?? ({ "conforme": "Confere", "divergente": "Diverge" }[l.situacao] ?? "Não verificado");
    tabela([...t.colunas, "Resultado"], t.linhas.map(l => ({
      celulas: [curto(l.celulas[0]), ...l.celulas.slice(1), resultado(l)],
      cor: l.situacao === "divergente" ? [...l.celulas.map(() => [20, 20, 20]), CORES.divergente] : undefined })),
      [...t.colunas.map((_, k) => (k ? 14 : 10)), 26]);
  }

  // comparação entre pranchas
  const doConjunto = conjunto.filter(a => a.situacao !== "conforme");
  if (doConjunto.length) {
    texto("Comparação entre as pranchas do conjunto", 12, "bold");
    for (const a of doConjunto) {
      texto(`${a.situacao.toUpperCase()} · ${a.item}`, 9, "bold", CORES[a.situacao]);
      if (a.detalhe) texto(a.detalhe, 8, "normal", [60, 60, 60], 3);
      const v = revisao("(conjunto)", a);
      if (v?.estado || v?.nota) texto(`Revisão: ${[rotulos[v.estado], v.nota].filter(Boolean).join(" — ")}`, 8, "italic", [40, 40, 120], 3);
    }
  }

  // apontamentos de cada prancha, com recorte
  for (const [n, r] of relatorios.entries()) {
    avisar(`montando ${n + 1} de ${relatorios.length}: ${r.nome}`);
    const lista = r.achados.filter(a => a.situacao !== "conforme");
    doc.addPage();
    y = M;
    texto(r.nome, 13, "bold");
    texto(`Tipo: ${r.tipo ?? "não identificado"} · ${lista.length} apontamento(s)`, 9, "normal", [90, 90, 90]);
    if (!lista.length) { texto("Nenhum apontamento: tudo o que foi lido confere.", 9); continue; }
    let img = null;
    try { img = await carregar(r.imagem); } catch { img = null; }
    const descartados = lista.filter(a => revisao(r.nome, a)?.estado === "falso");
    for (const s of ["divergente", "ausente", "não verificável"]) {
      const itens = lista.filter(a => a.situacao === s && revisao(r.nome, a)?.estado !== "falso");
      if (!itens.length) continue;
      y += 2;
      // o título da seção não fica sozinho no pé da página
      espaco(itens[0].caixa && img && s !== "não verificável" ? 70 : 22);
      texto(`${TITULOS[s]} (${itens.length})`, 11, "bold", CORES[s]);
      for (const a of itens) {
        espaco(a.caixa && img && s !== "não verificável" ? 60 : 14);
        texto(`${a.grupo ? a.grupo + " · " : ""}${a.item}`, 9, "bold");
        if (a.detalhe) texto(a.detalhe, 8.5, "normal", [50, 50, 50], 3);
        const v = revisao(r.nome, a);
        texto(`Revisão: ${v?.estado || v?.nota ? [rotulos[v.estado], v.nota].filter(Boolean).join(" — ") : "pendente"}`,
              8, "italic", v?.estado ? [40, 40, 120] : [150, 90, 0], 3);
        // recorte só onde ajuda a achar o erro: divergência e ausência localizadas
        if (a.caixa && img && s !== "não verificável") {
          // com o outro lado da comparação (detalhe ou linha do quadro), os dois recortes lado a lado
          const par = a.outra_caixa ? [[a.caixa, a.outra_legenda.endsWith("no desenho") ? "Linha no quadro de aço" : "Chamada no desenho"],
                                         [a.outra_caixa, a.outra_legenda]] : [[a.caixa]];
          const w = par.length > 1 ? (L - 9) / 2 : L * 0.6, h = w * 360 / 900;
          espaco(h + (par.length > 1 ? 7 : 3));
          par.forEach(([c, legenda], i) => {
            const x = M + 3 + i * (w + 3);
            if (legenda) {
              fonte(7.5, "normal", [90, 90, 90]);
              doc.text(latino(legenda), x, y + 3);
            }
            const yi = y + (legenda ? 4.5 : 0);
            doc.addImage(recorte(img, r, c), "JPEG", x, yi, w, h);
            doc.setDrawColor(200);
            doc.rect(x, yi, w, h);
          });
          y += h + (par.length > 1 ? 4.5 : 0) + 4;
        }
        y += 1.5;
      }
    }
    if (descartados.length) {
      y += 2;
      texto(`Descartados na revisão como alarme falso (${descartados.length})`, 10, "bold", [90, 90, 90]);
      for (const a of descartados) {
        const nota = revisao(r.nome, a)?.nota;
        texto(`${a.item}${nota ? " — " + nota : ""}`, 8, "normal", [90, 90, 90], 3);
      }
    }
  }

  // rodapé com o aviso e a numeração
  const paginas = doc.getNumberOfPages();
  for (let p = 1; p <= paginas; p++) {
    doc.setPage(p);
    fonte(7, "normal", [120, 120, 120]);
    doc.text(latino("Estimativa técnica · exige revisão humana antes de uso em obra"), M, ALTURA - 8);
    doc.text(`${p} / ${paginas}`, M + L, ALTURA - 8, { align: "right" });
  }
  avisar("");
  doc.save(`relatorio-conferencia-${new Date().toISOString().slice(0, 10)}.pdf`);
}
