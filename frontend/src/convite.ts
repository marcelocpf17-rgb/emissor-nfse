// Convite do contador que está sendo aceito: sobrevive à ida até a tela de entrada, só nesta aba do navegador.
const CHAVE = 'convite'
export type ConviteAberto = { link: string; email: string }

export function conviteGuardado(): ConviteAberto | null {
  try { return JSON.parse(sessionStorage.getItem(CHAVE) ?? 'null') } catch { return null }
}
export const guardarConvite = (c: ConviteAberto) => sessionStorage.setItem(CHAVE, JSON.stringify(c))
export const esquecerConvite = () => sessionStorage.removeItem(CHAVE)
