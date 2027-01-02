import { motor } from "./motor.js";
import { gerarPdf } from "./relatorio.js";
import { REVISOES, criarRevisoes, curto } from "./revisoes.js";

const SITUACOES = { "divergente": "divergente", "ausente": "ausente", "não verificável": "nv", "conforme": "conforme" };
const QUANTITATIVOS = ["Desenho × quadro", "Protensão", "Quadro de aço", "Resumo de aço", "Concreto"];
const $ = id => document.getElementById(id);
const relatorios = [], falhas = [], fila = [];
const originais = new Map();   // arquivos já escolhidos, para analisar de novo
const visiveis = new Set(["divergente", "ausente", "não verificável"]);
let conjunto = [], atual = "geral", zoom = 1, ocupado = false, ocultarRevisados = false;

const revisoes = criarRevisoes(localStorage), revisao = revisoes.ver;
const pendentes = r => r.achados.filter(a => a.situacao !== "conforme");

function el(tag, texto, cls) {
  const e = document.createElement(tag);
  if (texto !== undefined) e.textContent = texto;
  if (cls) e.className = cls;
  return e;
}

function estado(texto, girando = false) {
  $("estado").textContent = texto;
  $("estado").classList.toggle("ocupado", girando);
}

function adicionar(arquivos) {
  arquivos.forEach(f => originais.set(f.name, f));
  fila.push(...arquivos);
  if (!ocupado) processar();
}

async function processar() {
  ocupado = true;
  $("refazer").disabled = true;
  falhas.length = 0;
  let feitos = 0;
  while (fila.length) {
    const f = fila.shift(), inicio = Date.now();
    let fase = "";
    feitos += 1;
    const texto = () => estado(`Analisando ${feitos} de ${feitos + fila.length}: ${f.name} · ` +
      `${Math.round((Date.now() - inicio) / 1000)} s${fase ? " · " + fase : ""}`, true);
    texto();
    const relogio = setInterval(texto, 1000);
    try {
      if (!/\.(pdf|dwg|dxf)$/i.test(f.name)) throw new Error("o arquivo não é PDF, DWG nem DXF");
      const total = await motor.paginas(f, msg => { fase = msg; texto(); });
      const nomes = new Set();
      for (let pagina = 1; pagina <= total; pagina++) {
        const marca = total > 1 ? `página ${pagina} de ${total}` : "";
        fase = marca;
        texto();
        try {
          const r = await motor.analisar(f, msg => { fase = [marca, msg].filter(Boolean).join(" · "); texto(); }, pagina, total);
          r.arquivo = f.name;
          nomes.add(r.nome);
          revisoes.numerar(r.achados);
          const ja = relatorios.findIndex(x => x.nome === r.nome);
          if (ja >= 0) relatorios[ja] = r; else relatorios.push(r);
          await atualizarConjunto();
        } catch (e) {
          if (total === 1 || e.name === "NotReadableError") throw e;
          falhas.push(`${f.name} (pág. ${pagina}): ${e.message}`);   // capa ou memorial não impede as demais
        }
      }
      // o arquivo foi trocado por outro com menos páginas: as que sobraram da versão anterior saem
      const sobras = relatorios.filter(r => r.arquivo === f.name && !nomes.has(r.nome));
      if (sobras.length) {
        sobras.forEach(r => relatorios.splice(relatorios.indexOf(r), 1));
        atual = "geral";
        await atualizarConjunto();
      }
    } catch (e) {
      falhas.push(e.name === "NotReadableError" ? `${f.name}: o arquivo mudou no disco; adicione de novo`
        : `${f.name}: ${e.message}`);
    } finally {
      clearInterval(relogio);
    }
  }
  ocupado = false;
  estado(falhas.length ? "Falhas: " + falhas.join(" | ") : `${relatorios.length} prancha(s) analisada(s).`);
  desenhar();
}

async function atualizarConjunto() {
  conjunto = revisoes.numerar(await motor.conjunto(relatorios.map(({ imagem, achados, proprios, ...resto }) => resto)));
  agrupar();
  desenhar();
}

// o problema de documentação repetido em boa parte do conjunto vira um item só, na visão geral:
// cada prancha guarda a lista completa em "proprios" e mostra só o que é dela
function agrupar() {
  const fora = new Set(conjunto.flatMap(g => g.agrupa ? g.agrupa.pranchas.flatMap(n =>
    g.agrupa.pares.map(([item, detalhe]) => `${n}\u0000${item}\u0000${detalhe}`)) : []));
  for (const r of relatorios) {
    r.proprios ??= r.achados;
    r.achados = r.proprios.filter(a => !(a.grupo === "Documentação" && fora.has(`${r.nome}\u0000${a.item}\u0000${a.detalhe}`)));
    r.resumo = Object.fromEntries(Object.keys(r.resumo).map(s => [s, contar(r.achados, s)]));
  }
}

const contar = (achados, situacao) => achados.filter(a => a.situacao === situacao).length;

function visaoGeral() {
  const geral = $("geral");
  geral.replaceChildren(el("h2", "Visão geral"));
  const tabela = el("table"), cab = el("tr"), corpo = el("tbody");
  ["Prancha", "Divergências", "Ausência de informação", "Conferir à mão", "Revisados"]
    .forEach(t => cab.append(el("th", t)));
  const thead = el("thead");
  thead.append(cab);
  relatorios.forEach((r, i) => {
    const tr = el("tr");
    tr.tabIndex = 0;
    tr.append(el("td", r.nome));
    [[contar(r.achados, "divergente"), "alerta"], [contar(r.achados, "ausente"), "falta"], [contar(r.achados, "não verificável"), ""]]
      .forEach(([n, cls]) => tr.append(el("td", String(n), n ? cls : "")));
    const abertos = pendentes(r), feitos = abertos.filter(a => revisao(r.nome, a)?.estado).length;
    tr.append(el("td", abertos.length ? `${feitos} de ${abertos.length}` : "—", feitos === abertos.length ? "" : "falta"));
    tr.onclick = () => abrir(i);
    tr.onkeydown = e => { if (e.key === "Enter") abrir(i); };
    corpo.append(tr);
  });
  tabela.append(thead, corpo);
  geral.append(tabela);
}

const numero = (v, casas = 0) => v === null || v === undefined ? "—"
  : v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas });
const resultado = s => ({ "conforme": "Confere", "divergente": "Diverge" })[s] ?? "Não verificado";

// linhas das três tabelas, usadas na tela e no CSV
function quantitativos() {
  const desenho = [], aco = [], protensao = [], cabos = [], sem = [];
  relatorios.forEach((r, i) => {
    const q = r.quantitativos ?? {};
    if (!q.armadura && !q.cabos && !q.aco?.length && !q.protensao?.length) { sem.push(r.nome); return; }
    const problemas = r.achados.filter(a => a.situacao !== "conforme" && a.grupo === "Desenho × quadro"
      || a.situacao !== "conforme" && a.grupo === "Protensão" && a.item.includes("planta"));
    const situacao = problemas.some(a => a.situacao === "divergente") ? "divergente"
      : problemas.length ? "não verificável" : "conforme";
    const fracao = (certos, total) => total === undefined ? "—" : `${certos} de ${total}`;
    desenho.push({ i, situacao, celulas: [r.nome, fracao(q.armadura?.certas, q.armadura?.total),
      fracao(q.cabos?.certos, q.cabos?.total)], detalhe: problemas.map(a => `${a.item}: ${a.detalhe}`).join("; ") });
    const par = (planta, quadro) => `${planta ?? "—"} / ${quadro ?? "—"}`;
    for (const l of q.cabos_lista ?? []) cabos.push({ i, situacao: l.situacao,
      // sem cordoalhas na planta, "confere" vale só para o restante da linha
      rotulo: l.situacao === "conforme" && !l.cordoalhas_planta ? "Confere quantidade; cordoalhas não lidas" : undefined,
      celulas: [r.nome, l.cabo,
      par(l.cordoalhas_planta, l.cordoalhas), par(l.quantidade_planta, l.quantidade), numero(l.unitario_m, 1),
      numero(l.calculado_m, 1), numero(l.total_m, 1), l.ancoragens ?? "—"] });
    for (const l of q.aco ?? []) aco.push({ i, situacao: l.situacao, celulas: [r.nome,
      `${l.aco} Ø ${l.bitola.toLocaleString("pt-BR")}`, numero(l.quadro_m, 1), numero(l.resumo_m), numero(l.kg)] });
    for (const l of q.pesos ?? []) aco.push({ i, situacao: l.situacao, celulas: [r.nome, `Peso total ${l.aco}`,
      "—", "—", `${numero(l.informado_kg)} (soma ${numero(l.soma_kg)})`] });
    for (const l of q.protensao ?? []) protensao.push({ i, situacao: l.situacao, celulas: [r.nome,
      String(l.cordoalhas), numero(l.quadro_m, 1), numero(l.resumo_m, l.resumo_m % 1 ? 1 : 0), l.ancoragens,
      numero(l.kg)] });
  });
  return { sem, tabelas: [
    { titulo: "Desenho × quadro", colunas: ["Prancha", "Posições de armadura conferidas", "Cabos conferidos"],
      linhas: desenho },
    { titulo: "Cabos de protensão: planta × quadro",
      colunas: ["Prancha", "Cabo", "Cordoalhas (planta / quadro)", "Quantidade (planta / quadro)",
                "Comprimento unitário (m)", "Cordoalhas × quantidade × unitário (m)", "Total no quadro (m)",
                "Ancoragens"], linhas: cabos },
    { titulo: "Quadro de aço × resumo",
      colunas: ["Prancha", "Aço e bitola (mm)", "Soma do quadro (m)", "Resumo (m)", "Peso no resumo (kg)"],
      linhas: aco },
    { titulo: "Quadro de cabos × resumo de protensão",
      colunas: ["Prancha", "Cordoalhas Ø 12,7 por cabo", "Soma do quadro (m)", "Resumo (m)",
                "Ancoragens (ativas/passivas)", "Peso no resumo (kg)"], linhas: protensao },
  ] };
}

function visaoQuantitativos() {
  const geral = $("geral"), { tabelas, sem } = quantitativos();
  geral.replaceChildren();
  for (const t of tabelas) {
    if (!t.linhas.length) continue;
    const tabela = el("table"), thead = el("thead"), cab = el("tr"), corpo = el("tbody");
    [...t.colunas, "Resultado"].forEach(c => cab.append(el("th", c)));
    thead.append(cab);
    for (const l of t.linhas) {
      const tr = el("tr");
      tr.tabIndex = 0;
      l.celulas.forEach((c, k) => {
        const td = el("td", k ? c : curto(c));
        if (!k) td.title = c;
        tr.append(td);
      });
      tr.append(el("td", l.rotulo ?? resultado(l.situacao), { "divergente": "alerta", "não verificável": "falta" }[l.situacao]));
      if (l.detalhe) tr.title = l.detalhe;
      tr.onclick = () => abrir(l.i);
      tr.onkeydown = e => { if (e.key === "Enter") abrir(l.i); };
      corpo.append(tr);
    }
    tabela.append(thead, corpo);
    geral.append(el("h2", t.titulo), tabela);
  }
  if (sem.length) geral.append(el("p", `Sem quadro de aço ou de cabos lido: ${sem.join(", ")}.`));
}

function abrir(i) {
  atual = i;
  desenhar();
  $("vista").scrollTo(0, 0);
}

function desenhar() {
  const temDados = relatorios.length > 0;
  $("inicio").hidden = temDados;
  document.querySelector("main").hidden = !temDados;
  $("csv").disabled = !temDados;
  $("pdf").disabled = !temDados || ocupado;
  $("refazer").disabled = ocupado || !originais.size;
  if (!temDados) return;

  const abas = $("abas");
  abas.replaceChildren();
  const rotulos = [["geral", "Visão geral e comparação entre pranchas"], ["quant", "Quantitativos"],
    ...relatorios.map((r, i) => [i, `${r.nome} · ${r.resumo["divergente"]} diverg. · ${r.resumo["ausente"]} ausentes`])];
  for (const [chave, texto] of rotulos) {
    const b = el("button", texto, chave === atual ? "ativa" : "");
    b.onclick = () => abrir(chave);
    abas.append(b);
  }

  const r = typeof atual === "number" ? relatorios[atual] : null;
  // na aba de quantitativos a lista reúne o que não confere em todas as pranchas
  const achados = r ? r.achados.map(a => ({ ...a, prancha: r.nome }))
    : atual === "geral" ? conjunto.map(a => ({ ...a, prancha: "(conjunto)" }))
    : relatorios.flatMap(x => x.achados
      .filter(a => QUANTITATIVOS.includes(a.grupo))
      .map(a => ({ ...a, prancha: x.nome, caixa: null, rotulo: `${curto(x.nome)} · ${a.item}` })));
  const filtros = $("filtros");
  filtros.replaceChildren();
  for (const s of Object.keys(SITUACOES)) {
    const b = el("button", `${s} (${contar(achados, s)})`);
    b.setAttribute("aria-pressed", visiveis.has(s));
    b.onclick = () => { visiveis.has(s) ? visiveis.delete(s) : visiveis.add(s); desenhar(); };
    filtros.append(b);
  }
  const revisados = achados.filter(a => a.situacao !== "conforme" && revisao(a.prancha, a)?.estado).length;
  const br = el("button", `ocultar revisados (${revisados})`);
  br.setAttribute("aria-pressed", ocultarRevisados);
  br.onclick = () => { ocultarRevisados = !ocultarRevisados; desenhar(); };
  filtros.append(br);

  const lista = $("lista");
  lista.replaceChildren();
  const mostrados = achados.filter(a => visiveis.has(a.situacao)
    && !(ocultarRevisados && revisao(a.prancha, a)?.estado));
  const blocos = r
    ? [["Quantitativos", mostrados.filter(a => QUANTITATIVOS.includes(a.grupo))],
       ["Documentação", mostrados.filter(a => !QUANTITATIVOS.includes(a.grupo))]]
    : [[atual === "geral" ? "Entre pranchas" : "Quantitativos de todas as pranchas", mostrados]];
  for (const [titulo, itens] of blocos) {
    if (!itens.length) continue;
    const ul = el("ul");
    for (const a of itens) {
      const li = el("li", undefined, SITUACOES[a.situacao]);
      li.append(el("small", a.grupo ? `${a.situacao} · ${a.grupo}` : a.situacao), el("b", a.rotulo ?? a.item));
      if (a.detalhe) li.append(el("span", a.detalhe));
      if (a.situacao !== "conforme") li.append(controleRevisao(a));
      if (a.caixa && r) {
        li.classList.add("clicavel");
        li.tabIndex = 0;
        li.onclick = () => marcar(a, li);
        li.onkeydown = e => { if (e.key === "Enter") marcar(a, li); };
      }
      ul.append(li);
    }
    lista.append(el("h2", titulo), ul);
  }
  if (!mostrados.length) lista.append(el("p", "Nada a mostrar com os filtros atuais."));

  if (r) $("geral").replaceChildren();
  else if (atual === "geral") visaoGeral();
  else visaoQuantitativos();
  const img = $("img");
  img.hidden = !r;
  $("controles").hidden = !r;
  if (r && img.getAttribute("src") !== r.imagem) { img.src = r.imagem; img.alt = `Prancha ${r.nome}`; ampliar(1); }
  $("marca").style.display = "none";
  mostrarPar(null);
}

function controleRevisao(a) {
  const caixa = el("div", undefined, "revisao"), feita = revisao(a.prancha, a) ?? {};
  caixa.onclick = e => e.stopPropagation();
  caixa.onkeydown = e => e.stopPropagation();
  for (const [k, texto] of Object.entries(REVISOES)) {
    const b = el("button", texto, k);
    b.setAttribute("aria-pressed", feita.estado === k);
    b.onclick = () => { revisoes.gravar(a.prancha, a, { estado: feita.estado === k ? undefined : k }); desenhar(); };
    caixa.append(b);
  }
  const nota = el("input");
  Object.assign(nota, { type: "text", value: feita.nota ?? "", placeholder: "Observação da revisão" });
  nota.setAttribute("aria-label", `Observação sobre ${a.item}`);
  nota.onchange = () => revisoes.gravar(a.prancha, a, { nota: nota.value.trim() || undefined });
  caixa.append(nota);
  const atuais = relatorios.find(r => r.nome === a.prancha)?.proprios ?? conjunto;
  const antes = revisoes.anterior(a.prancha, a, atuais);
  if (antes) caixa.append(el("small", "Marcação anterior deste item, que pode ter sido com outros valores: "
    + [REVISOES[antes.estado], antes.nota].filter(Boolean).join(" — ") + ". Confira e marque de novo."));
  return caixa;
}

async function marcar(a, li) {
  document.querySelectorAll("li.foco").forEach(x => x.classList.remove("foco"));
  li.classList.add("foco");
  await $("img").decode();
  focar(a.caixa);
  mostrarPar(a.outra_caixa && { caixa: a.outra_caixa, legenda: a.outra_legenda,
                                volta: { caixa: a.caixa, legenda: lado(a) } });
}

// legenda do próprio apontamento quando ele vai para o painel
const lado = a => a.outra_legenda?.endsWith("no desenho") ? "Linha no quadro de aço" : "Chamada no desenho";

// o outro lado da comparação (detalhe do desenho ou linha do quadro) num painel ao lado
function mostrarPar(par) {
  const fig = $("par");
  fig.hidden = !par;
  if (!par) return;
  // fora da área que rola: fica no canto da vista, qualquer que seja o trecho mostrado
  const caixaVista = $("vista").getBoundingClientRect();
  Object.assign(fig.style, { top: `${Math.max(caixaVista.top, 0) + 8}px`,
                             right: `${Math.max(innerWidth - caixaVista.right, 0) + 16}px` });
  const img = $("img"), r = relatorios[atual], k = img.naturalWidth / r.largura;
  const tela = fig.querySelector("canvas"), g = tela.getContext("2d");
  const [x0, y0, x1, y1] = par.caixa.map(v => v * k), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const escala = Math.max((x1 - x0 + 40 * k) / tela.width, (y1 - y0 + 30 * k) / tela.height, 160 * k / tela.width);
  const w = tela.width * escala, h = tela.height * escala;
  g.fillStyle = "#fff";
  g.fillRect(0, 0, tela.width, tela.height);
  g.drawImage(img, cx - w / 2, cy - h / 2, w, h, 0, 0, tela.width, tela.height);
  g.strokeStyle = "#1f5fbf";
  g.lineWidth = 2;
  g.strokeRect((x0 - (cx - w / 2)) / escala - 4, (y0 - (cy - h / 2)) / escala - 4,
               (x1 - x0) / escala + 8, (y1 - y0) / escala + 8);
  fig.querySelector("span").textContent = par.legenda;
  $("trocar").onclick = () => {
    focar(par.caixa);
    mostrarPar({ ...par.volta, volta: { caixa: par.caixa, legenda: par.legenda } });
  };
}
$("fechar-par").onclick = () => mostrarPar(null);

function focar(caixa) {
  const r = relatorios[atual], v = $("vista");
  const [x0, y0, x1, y1] = caixa;
  // trecho pequeno: zoom 3; detalhe grande: o zoom em que ele cabe na vista
  const k1 = v.clientWidth / r.largura;
  const cabe = 0.9 * Math.min(v.clientWidth / ((x1 - x0) * k1), v.clientHeight / ((y1 - y0) * k1));
  const alvo = Math.max(1, Math.min(Math.max(zoom, 3), cabe));
  if (Math.abs(alvo - zoom) > 0.01) ampliar(alvo);
  const k = $("img").clientWidth / r.largura, m = $("marca");
  m.classList.toggle("grande", (x1 - x0) * (y1 - y0) > 40000);
  Object.assign(m.style, { display: "block", left: `${x0 * k - 6}px`, top: `${y0 * k - 6}px`,
                           width: `${(x1 - x0) * k + 12}px`, height: `${(y1 - y0) * k + 12}px` });
  v.scrollTo({ left: (x0 + x1) / 2 * k - v.clientWidth / 2, top: (y0 + y1) / 2 * k - v.clientHeight / 2 });
  if (window.matchMedia("(max-width:800px)").matches) v.scrollIntoView({ behavior: "smooth" });
}

function ampliar(z) {
  zoom = Math.min(5, Math.max(1, z));
  $("folha").style.width = `${zoom * 100}%`;
  $("marca").style.display = "none";
}
$("mais").onclick = () => ampliar(zoom + 1);
$("menos").onclick = () => ampliar(zoom - 1);
$("inteira").onclick = () => ampliar(1);

$("refazer").onclick = () => adicionar([...originais.values()]);

document.querySelectorAll("input.arquivos").forEach(i => i.onchange = () => {
  adicionar([...i.files]);
  i.value = "";
});
addEventListener("dragover", e => { e.preventDefault(); document.body.classList.add("arrastando"); });
addEventListener("dragleave", e => { if (!e.relatedTarget) document.body.classList.remove("arrastando"); });
addEventListener("drop", e => {
  e.preventDefault();
  document.body.classList.remove("arrastando");
  adicionar([...e.dataTransfer.files]);
});

$("csv").onclick = () => {
  // apóstrofo evita que a planilha trate texto da prancha como fórmula
  const c = v => `"${String(v ?? "").replace(/^([=+\-@])/, "'$1").replace(/"/g, '""')}"`;
  const linhas = [["prancha", "situação", "grupo", "item", "detalhe", "revisão", "observação da revisão"]];
  const rev = (prancha, a) => { const v = revisao(prancha, a) ?? {}; return [REVISOES[v.estado] ?? "", v.nota ?? ""]; };
  relatorios.forEach(r => r.achados.forEach(a => linhas.push([r.nome, a.situacao, a.grupo, a.item, a.detalhe, ...rev(r.nome, a)])));
  conjunto.forEach(a => linhas.push(["(conjunto)", a.situacao, "Comparação", a.item, a.detalhe, ...rev("(conjunto)", a)]));
  for (const t of quantitativos().tabelas) {
    for (const l of t.linhas) {
      const valores = t.colunas.slice(1).map((nome, k) => `${nome}: ${l.celulas[k + 1]}`).join("; ");
      linhas.push([l.celulas[0], l.rotulo ?? resultado(l.situacao), "Quantitativos: " + t.titulo, l.celulas[1], valores]);
    }
  }
  const blob = new Blob(["\ufeff" + linhas.map(l => l.map(c).join(";")).join("\r\n")], { type: "text/csv" });
  const link = el("a");
  link.href = URL.createObjectURL(blob);
  link.download = "conferencia-pranchas.csv";
  link.click();
  URL.revokeObjectURL(link.href);
};

$("pdf").onclick = async () => {
  if (ocupado) return;
  ocupado = true;
  $("pdf").disabled = true;
  try {
    await gerarPdf({ relatorios, conjunto, tabelas: quantitativos().tabelas, revisao, rotulos: REVISOES,
                     avisar: msg => estado(msg, !!msg) });
    estado("Relatório PDF gerado.");
  } catch (e) {
    estado("Falha ao gerar o PDF: " + e.message);
  } finally {
    ocupado = false;
    desenhar();
  }
};

$("onde").textContent = motor.onde;
motor.preparar(msg => { if (!ocupado) estado(msg, !!msg); })
  .catch(e => estado("Falha ao carregar o motor de análise: " + e.message));
desenhar();
