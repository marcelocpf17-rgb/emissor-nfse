import { useCallback, useEffect, useState } from 'react'
import { api, formatarNumero, mensagens, paraNumero, reais, type Margem } from './api'
import { Aviso, Botao, CampoNumero, Cartao, Erros, Escolha } from './ui'

type Previa = { minimo: string | null; sobra: string | null; margem_definida: boolean }
const semZeros = (v: string | null) => formatarNumero(v).replace(/,00$/, '')

// Prévia calculada no servidor enquanto a pessoa digita o custo e o valor.
export function usePrevia(custo?: string | null, valor?: string | null): Previa | null {
  const [p, setP] = useState<Previa | null>(null)
  const c = paraNumero(custo), v = paraNumero(valor)
  useEffect(() => {
    if (c === null) { setP(null); return }
    let vivo = true
    const t = setTimeout(() => {
      api.get(`/margem/calcular?custo=${c}${v ? `&valor=${v}` : ''}`).then((r) => { if (vivo) setP(r) }).catch(() => { if (vivo) setP(null) })
    }, 250)
    return () => { vivo = false; clearTimeout(t) }
  }, [c, v])
  return p
}

export function PreviaMargem({ custo, valor }: { custo?: string | null; valor?: string | null }) {
  const p = usePrevia(custo, valor)
  const v = Number(paraNumero(valor))
  if (!p?.minimo) return null
  const nome = p.margem_definida ? 'Valor mínimo' : 'Valor para empatar (margem ainda não definida)'
  if (!v) return <Aviso>{nome}: {reais(p.minimo)}.</Aviso>
  if (Number(p.sobra) < 0) return <Aviso tipo="atencao">Prejuízo de {reais(-Number(p.sobra))} neste valor. {nome}: {reais(p.minimo)}.</Aviso>
  if (v < Number(p.minimo)) return <Aviso tipo="atencao">Abaixo do valor mínimo de {reais(p.minimo)}. Neste valor, sobram {reais(p.sobra)}. Você pode salvar mesmo assim.</Aviso>
  return <Aviso>Neste valor, sobram cerca de {reais(p.sobra)}. {nome}: {reais(p.minimo)}.</Aviso>
}

export function CartaoMargem({ mudou }: { mudou: () => void }) {
  const [m, setM] = useState<Margem | null>(null)
  const [f, setF] = useState<{ tipo: string; margem: string; imposto: string } | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  const carregar = useCallback(() => { api.get('/margem').then(setM).catch(() => {}) }, [])
  useEffect(carregar, [carregar])
  if (!m) return null

  async function salvar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setOcupado(true)
    try {
      setM(await api.put('/margem', { tipo: f!.tipo, margem: paraNumero(f!.margem) ?? '0', imposto: paraNumero(f!.imposto) ?? '0' }))
      setF(null); mudou()
    } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado(false) }
  }
  const editar = () => setF({ tipo: m.tipo ?? 'percentual', margem: formatarNumero(m.margem), imposto: formatarNumero(m.imposto) })

  return (
    <Cartao className="mb-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1 basis-60">
          <h2 className="font-semibold text-slate-900">Margem mínima</h2>
          <p className="mt-0.5 text-sm text-slate-600">{m.tipo
            ? `${m.tipo === 'reais' ? `${reais(m.margem)} por venda` : `${semZeros(m.margem)}% do preço`}, com imposto estimado de ${semZeros(m.imposto)}%.`
            : 'Defina quanto quer ganhar por venda para o Drux calcular o valor mínimo de cada serviço.'}</p>
        </div>
        {!f && <Botao tipo="secundario" onClick={editar}>{m.tipo ? 'Mudar' : 'Definir margem'}</Botao>}
      </div>
      {f && (
        <form onSubmit={salvar} className="mt-4 grid items-start gap-4 border-t border-slate-100 pt-4 sm:grid-cols-3">
          <Escolha rotulo="Tipo de margem" value={f.tipo} onChange={(e) => setF({ ...f, tipo: e.target.value })} opcoes={[['percentual', 'Percentual do preço'], ['reais', 'Valor fixo por venda']]} />
          <CampoNumero rotulo="Margem mínima" required unidade={f.tipo === 'reais' ? 'R$' : '%'} valor={f.margem} mudar={(v) => setF((x) => x && { ...x, margem: v })} />
          <CampoNumero rotulo="Imposto estimado" required unidade="%" valor={f.imposto} mudar={(v) => setF((x) => x && { ...x, imposto: v })}
            ajuda={m.imposto_do_cadastro && Number(m.imposto) ? 'Veio da carga do Simples em Minha empresa.' : undefined} />
          <p className="text-xs text-slate-500 sm:col-span-3">O imposto é só uma estimativa sobre o preço. Confirme o percentual com um contador habilitado.</p>
          <div className="sm:col-span-3"><Erros lista={erros} /></div>
          <div className="flex justify-end gap-2 sm:col-span-3">
            <Botao type="button" tipo="secundario" onClick={() => { setF(null); setErros([]) }}>Desistir</Botao>
            <Botao carregando={ocupado}>Salvar</Botao>
          </div>
        </form>
      )}
    </Cartao>
  )
}
