// revisão humana de cada apontamento, guardada neste navegador
export const REVISOES = { "confirmado": "Erro confirmado", "falso": "Alarme falso", "corrigido": "Corrigido" };
const LOCAL = "revisoes-pranchas", SEP = "\u0000";

export function criarRevisoes(armazem) {
  const dados = JSON.parse(armazem.getItem(LOCAL) || "{}");
  const base = (prancha, a) => `${prancha}|${a.grupo ?? ""}|${a.item}`;
  // o detalhe traz os valores comparados: se eles mudam, é outro apontamento e a marcação não vale mais
  const chave = (prancha, a) => [base(prancha, a), a.detalhe ?? "", a.vez ?? 1].join(SEP);
  return {
    // apontamentos de texto idêntico na mesma prancha são distinguidos pela ordem
    numerar(achados) {
      const vistos = new Map();
      for (const a of achados) {
        const k = [a.grupo ?? "", a.item, a.detalhe ?? ""].join(SEP);
        vistos.set(k, (vistos.get(k) ?? 0) + 1);
        a.vez = vistos.get(k);
      }
      return achados;
    },
    ver: (prancha, a) => dados[chave(prancha, a)],
    gravar(prancha, a, mudanca) {
      const k = chave(prancha, a), nova = { ...(dados[k] ?? {}), ...mudanca };
      if (!nova.estado && !nova.nota) delete dados[k]; else dados[k] = nova;
      armazem.setItem(LOCAL, JSON.stringify(dados));
    },
    // marcação do mesmo item com outros valores, ou da versão antiga do app, que não guardava os valores.
    // Só informa: não conta como revisado. "atuais" são os apontamentos que a prancha tem agora
    anterior(prancha, a, atuais) {
      const b = base(prancha, a), emUso = new Set(atuais.map(x => chave(prancha, x)));
      if (dados[chave(prancha, a)]) return undefined;
      const k = Object.keys(dados).findLast(k => (k === b || k.startsWith(b + SEP)) && !emUso.has(k));
      return k === undefined ? undefined : dados[k];
    },
  };
}

// '725-IDGP-EST-…' vira '725' nas tabelas; num PDF de várias pranchas, a página as distingue
export const curto = nome => /^\d{3}-/.test(nome)
  ? nome.split("-")[0] + (nome.match(/ \(pág\. \d+\)$/)?.[0] ?? "") : nome;
