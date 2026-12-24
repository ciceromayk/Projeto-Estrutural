import { motor } from "./motor.js";

const SITUACOES = { "divergente": "divergente", "ausente": "ausente", "não verificável": "nv", "conforme": "conforme" };
const QUANTITATIVOS = ["Desenho × quadro", "Protensão", "Quadro de aço", "Resumo de aço", "Concreto"];
const $ = id => document.getElementById(id);
const relatorios = [], falhas = [], fila = [];
const visiveis = new Set(["divergente", "ausente", "não verificável"]);
let conjunto = [], atual = "geral", zoom = 1, ocupado = false;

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
  fila.push(...arquivos);
  if (!ocupado) processar();
}

async function processar() {
  ocupado = true;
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
      if (!/\.pdf$/i.test(f.name)) throw new Error("o arquivo não é um PDF");
      const r = await motor.analisar(f, msg => { fase = msg; texto(); });
      const ja = relatorios.findIndex(x => x.nome === r.nome);
      if (ja >= 0) relatorios[ja] = r; else relatorios.push(r);
      conjunto = await motor.conjunto(relatorios.map(({ imagem, achados, ...resto }) => resto));
      desenhar();
    } catch (e) {
      falhas.push(`${f.name}: ${e.message}`);
    } finally {
      clearInterval(relogio);
    }
  }
  ocupado = false;
  estado(falhas.length ? "Falhas: " + falhas.join(" | ") : `${relatorios.length} prancha(s) analisada(s).`);
  desenhar();
}

const contar = (achados, situacao, quantitativo) => achados.filter(a =>
  a.situacao === situacao && (quantitativo === undefined || QUANTITATIVOS.includes(a.grupo) === quantitativo)).length;

function visaoGeral() {
  const geral = $("geral");
  geral.replaceChildren(el("h2", "Visão geral"));
  const tabela = el("table"), cab = el("tr"), corpo = el("tbody");
  ["Prancha", "Divergências de quantitativos", "Divergências de documentação", "Ausentes", "Conferir à mão"]
    .forEach(t => cab.append(el("th", t)));
  const thead = el("thead");
  thead.append(cab);
  relatorios.forEach((r, i) => {
    const tr = el("tr");
    tr.tabIndex = 0;
    tr.append(el("td", r.nome));
    [[contar(r.achados, "divergente", true), "alerta"], [contar(r.achados, "divergente", false), "alerta"],
     [contar(r.achados, "ausente"), "falta"], [contar(r.achados, "não verificável"), ""]]
      .forEach(([n, cls]) => tr.append(el("td", String(n), n ? cls : "")));
    tr.onclick = () => abrir(i);
    tr.onkeydown = e => { if (e.key === "Enter") abrir(i); };
    corpo.append(tr);
  });
  tabela.append(thead, corpo);
  geral.append(tabela);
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
  if (!temDados) return;

  const abas = $("abas");
  abas.replaceChildren();
  const rotulos = [["geral", "Visão geral e comparação entre pranchas"],
    ...relatorios.map((r, i) => [i, `${r.nome} · ${r.resumo["divergente"]} diverg. · ${r.resumo["ausente"]} ausentes`])];
  for (const [chave, texto] of rotulos) {
    const b = el("button", texto, chave === atual ? "ativa" : "");
    b.onclick = () => abrir(chave);
    abas.append(b);
  }

  const r = atual === "geral" ? null : relatorios[atual];
  const achados = r ? r.achados : conjunto;
  const filtros = $("filtros");
  filtros.replaceChildren();
  for (const s of Object.keys(SITUACOES)) {
    const b = el("button", `${s} (${contar(achados, s)})`);
    b.setAttribute("aria-pressed", visiveis.has(s));
    b.onclick = () => { visiveis.has(s) ? visiveis.delete(s) : visiveis.add(s); desenhar(); };
    filtros.append(b);
  }

  const lista = $("lista");
  lista.replaceChildren();
  const mostrados = achados.filter(a => visiveis.has(a.situacao));
  const blocos = r
    ? [["Quantitativos", mostrados.filter(a => QUANTITATIVOS.includes(a.grupo))],
       ["Documentação", mostrados.filter(a => !QUANTITATIVOS.includes(a.grupo))]]
    : [["Entre pranchas", mostrados]];
  for (const [titulo, itens] of blocos) {
    if (!itens.length) continue;
    const ul = el("ul");
    for (const a of itens) {
      const li = el("li", undefined, SITUACOES[a.situacao]);
      li.append(el("small", a.grupo ? `${a.situacao} · ${a.grupo}` : a.situacao), el("b", a.item));
      if (a.detalhe) li.append(el("span", a.detalhe));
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

  if (r) $("geral").replaceChildren(); else visaoGeral();
  const img = $("img");
  img.hidden = !r;
  $("controles").hidden = !r;
  if (r && img.getAttribute("src") !== r.imagem) { img.src = r.imagem; img.alt = `Prancha ${r.nome}`; ampliar(1); }
  $("marca").style.display = "none";
}

async function marcar(a, li) {
  document.querySelectorAll("li.foco").forEach(x => x.classList.remove("foco"));
  li.classList.add("foco");
  await $("img").decode();
  if (zoom < 3) ampliar(3);
  const r = relatorios[atual], k = $("img").clientWidth / r.largura;
  const [x0, y0, x1, y1] = a.caixa, m = $("marca"), v = $("vista");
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
  const linhas = [["prancha", "situação", "grupo", "item", "detalhe"]];
  relatorios.forEach(r => r.achados.forEach(a => linhas.push([r.nome, a.situacao, a.grupo, a.item, a.detalhe])));
  conjunto.forEach(a => linhas.push(["(conjunto)", a.situacao, "Comparação", a.item, a.detalhe]));
  const blob = new Blob(["\ufeff" + linhas.map(l => l.map(c).join(";")).join("\r\n")], { type: "text/csv" });
  const link = el("a");
  link.href = URL.createObjectURL(blob);
  link.download = "conferencia-pranchas.csv";
  link.click();
  URL.revokeObjectURL(link.href);
};

$("onde").textContent = motor.onde;
motor.preparar(msg => { if (!ocupado) estado(msg, !!msg); })
  .catch(e => estado("Falha ao carregar o motor de análise: " + e.message));
desenhar();
