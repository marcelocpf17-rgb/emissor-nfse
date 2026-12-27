// Pesquisa nas listas: não diferencia maiúsculas nem acentos e aceita códigos com ou sem pontuação.
export const sem = (s: string) => s.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim()

const semPontos = (s: string) => sem(s).replace(/[^0-9a-z]/g, '')

type Texto = string | null | undefined

/** Todas as palavras digitadas precisam aparecer, em qualquer ordem, nos textos ou nos códigos (CPF, CNPJ, NBS…). */
export function combina(busca: string, textos: Texto[], codigos: Texto[]) {
  const palavras = sem(busca).split(/\s+/).filter(semPontos)
  const texto = sem(textos.filter(Boolean).join(' '))
  const cods = codigos.map((c) => semPontos(c ?? ''))
  // junto de um nome, número curto é parte do nome ("Plano 2"), não pedaço de código
  const minimo = /[a-z]/.test(sem(busca)) ? 3 : 1
  return palavras.every((p) => {
    const cod = semPontos(p)
    return texto.includes(p) || (/\d/.test(p) && cod.length >= minimo && cods.some((c) => c.includes(cod)))
  })
}
