// análise feita no próprio navegador: o mesmo código Python, via Pyodide
const PDFJS = "https://cdn.jsdelivr.net/npm/pdfjs-dist@4.10.38/build/";
const LARGURA_IMAGEM = 3600;
const LIMITE = 50 * 1024 * 1024;

let worker, pronto, proximo = 0, avisar = () => {};
const pedidos = new Map();

function iniciar() {
  worker = new Worker("worker.js", { type: "module" });
  pronto = new Promise((ok, erro) => {
    worker.onmessage = ({ data }) => {
      if (data.fase !== undefined) return avisar(data.fase);
      if (data.pronto) return ok();
      if (data.falhaInicial) return erro(new Error(data.falhaInicial));
      const p = pedidos.get(data.id);
      pedidos.delete(data.id);
      data.erro ? p.erro(new Error(data.erro)) : p.ok(data.resposta);
    };
    worker.onerror = () => {
      const e = new Error("não foi possível carregar o motor (verifique a conexão e recarregue a página)");
      erro(e);
      pedidos.forEach(p => p.erro(e));
      pedidos.clear();
    };
  });
}

async function pedir(mensagem, transferir = []) {
  await pronto;
  const id = ++proximo;
  return new Promise((ok, erro) => {
    pedidos.set(id, { ok, erro });
    worker.postMessage({ id, ...mensagem }, transferir);
  });
}

async function imagem(dados, numero) {
  const pdfjs = await import(PDFJS + "pdf.min.mjs");
  pdfjs.GlobalWorkerOptions.workerSrc = PDFJS + "pdf.worker.min.mjs";
  const tarefa = pdfjs.getDocument({ data: dados, isEvalSupported: false });
  try {
    const pagina = await (await tarefa.promise).getPage(numero);
    const janela = pagina.getViewport({ scale: LARGURA_IMAGEM / pagina.getViewport({ scale: 1 }).width });
    const tela = document.createElement("canvas");
    tela.width = Math.round(janela.width);
    tela.height = Math.round(janela.height);
    await pagina.render({ canvasContext: tela.getContext("2d"), viewport: janela }).promise;
    const blob = await new Promise(ok => tela.toBlob(ok, "image/png"));
    return URL.createObjectURL(blob);
  } finally {
    await tarefa.destroy();
  }
}

export const motor = {
  onde: "A análise roda no seu navegador. As pranchas não são enviadas a nenhum servidor.",
  preparar(mostrar) {
    avisar = mostrar;
    iniciar();
    return pronto;
  },
  async paginas(f, mostrar) {
    if (f.size > LIMITE) throw new Error("arquivo maior que 50 MB");
    if (/\.(dwg|dxf)$/i.test(f.name)) return 1;
    avisar = mostrar;
    const dados = await f.arrayBuffer();
    return pedir({ tipo: "paginas", dados }, [dados]);
  },
  async analisar(f, mostrar, pagina = 1, total = 1) {
    if (f.size > LIMITE) throw new Error("arquivo maior que 50 MB");
    avisar = mostrar;
    const dados = await f.arrayBuffer();
    const copia = dados.slice(0);
    mostrar("lendo a prancha");
    const relatorio = JSON.parse(await pedir({ tipo: "analisar", nome: f.name, pagina, total, dados }, [dados]));
    if (!relatorio.imagem) {   // DXF e DWG já vêm com o desenho em SVG
      mostrar("desenhando");
      relatorio.imagem = await imagem(new Uint8Array(copia), pagina);
    }
    return relatorio;
  },
  async conjunto(relatorios) {
    return JSON.parse(await pedir({ tipo: "conjunto", dados: JSON.stringify(relatorios) }));
  },
};
