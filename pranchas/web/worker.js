// roda o motor Python fora da linha principal, para a página não travar
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/pyodide.mjs";

async function preparar() {
  postMessage({ fase: "Carregando o motor de análise (só demora na primeira vez)…" });
  const py = await loadPyodide();
  interprete = py;
  const rodas = await (await fetch("rodas.json")).json();
  await py.loadPackage(["numpy", "Pillow", "cryptography", "charset-normalizer"]);
  await py.loadPackage(rodas.map(r => new URL(r, self.location.href).href));
  const pacote = await (await fetch("pranchas.zip")).arrayBuffer();
  py.unpackArchive(pacote, "zip");
  const ponte = py.pyimport("pranchas.navegador");
  postMessage({ fase: "" });
  return ponte;
}

const DWG = "https://cdn.jsdelivr.net/npm/@mlightcad/libredwg-web@0.10.0/";
let cad, conversor, interprete;

// bibliotecas de CAD só são baixadas quando aparece o primeiro DXF ou DWG
async function prepararCad(py) {
  const rodas = await (await fetch("rodas-cad.json")).json();
  await py.loadPackage(["pyparsing", "fonttools", "typing-extensions"]);
  await py.loadPackage(rodas.map(r => new URL(r, self.location.href).href));
}

async function converterDwg(dados) {
  conversor ??= import(DWG + "dist/libredwg-web.js").then(m => m.LibreDwg.create(DWG + "wasm"));
  const dxf = (await conversor).dwg_write_dxf(dados);
  if (!dxf) throw new Error("não foi possível converter o DWG; salve como DXF ou plote em PDF");
  return dxf.slice();
}

const motor = preparar();
motor.then(() => postMessage({ pronto: true }), e => postMessage({ falhaInicial: e.message }));

onmessage = async ({ data }) => {
  try {
    const ponte = await motor;
    let resposta;
    if (data.tipo === "analisar") {
      let dados = new Uint8Array(data.dados);
      if (/\.(dwg|dxf)$/i.test(data.nome)) {
        postMessage({ fase: "preparando o leitor de CAD" });
        await (cad ??= prepararCad(interprete));
        if (/\.dwg$/i.test(data.nome)) {
          postMessage({ fase: "convertendo o DWG" });
          dados = await converterDwg(data.dados);
        }
        postMessage({ fase: "lendo o desenho" });
      }
      resposta = ponte.analisar_bytes(dados, data.nome, data.pagina, data.total);
    } else if (data.tipo === "paginas") {
      resposta = ponte.contar(new Uint8Array(data.dados));
    } else {
      resposta = ponte.conjunto(data.dados);
    }
    postMessage({ id: data.id, resposta });
  } catch (e) {
    // do rastro do Python, só a última linha interessa a quem usa
    const linha = e.message.trim().split("\n").pop().replace(/^\w+(Error|Exception):\s*/, "");
    postMessage({ id: data.id, erro: linha });
  }
};
