// análise feita pelo servidor local em Python (python -m pranchas.servidor)
async function enviar(url, corpo) {
  const r = await fetch(url, { method: "POST", headers: { "X-Pranchas": "1" }, body: corpo });
  const j = await r.json();
  if (!r.ok) throw new Error(j.erro || r.statusText);
  return j;
}

export const motor = {
  onde: "A análise roda neste computador. Nenhuma prancha é enviada a serviços externos.",
  preparar: async () => {},
  paginas: async f => (await enviar("paginas", f)).paginas,
  analisar: (f, mostrar, pagina = 1, total = 1) =>
    enviar(`analisar?nome=${encodeURIComponent(f.name)}&pagina=${pagina}&total=${total}`, f),
  conjunto: async relatorios => (await enviar("conjunto", JSON.stringify(relatorios))).achados,
};
