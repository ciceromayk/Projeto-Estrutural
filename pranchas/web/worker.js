// roda o motor Python fora da linha principal, para a página não travar
import { loadPyodide } from "https://cdn.jsdelivr.net/pyodide/v0.28.3/full/pyodide.mjs";

async function preparar() {
  postMessage({ fase: "Carregando o motor de análise (só demora na primeira vez)…" });
  const py = await loadPyodide();
  const rodas = await (await fetch("rodas.json")).json();
  await py.loadPackage(["numpy", "Pillow", "cryptography", "charset-normalizer"]);
  await py.loadPackage(rodas.map(r => new URL(r, self.location.href).href));
  const pacote = await (await fetch("pranchas.zip")).arrayBuffer();
  py.unpackArchive(pacote, "zip");
  const ponte = py.pyimport("pranchas.navegador");
  postMessage({ fase: "" });
  return ponte;
}

const motor = preparar();
motor.then(() => postMessage({ pronto: true }), e => postMessage({ falhaInicial: e.message }));

onmessage = async ({ data }) => {
  try {
    const ponte = await motor;
    const resposta = data.tipo === "analisar"
      ? ponte.analisar_bytes(new Uint8Array(data.dados), data.nome)
      : ponte.conjunto(data.dados);
    postMessage({ id: data.id, resposta });
  } catch (e) {
    // do rastro do Python, só a última linha interessa a quem usa
    const linha = e.message.trim().split("\n").pop().replace(/^\w+(Error|Exception):\s*/, "");
    postMessage({ id: data.id, erro: linha });
  }
};
