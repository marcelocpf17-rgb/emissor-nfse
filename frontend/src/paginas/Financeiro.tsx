import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react'
import { api, CATEGORIAS, data, formatarNumero, hoje, mensagens, paraNumero, reais, type ContaBanco, type Lancamento } from '../api'
import { Extrato } from '../banco'
import { confirmar } from '../confirmar'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Etiqueta, Janela, Titulo } from '../ui'

type Aberto = { total: string; quantidade: number; vencido: string; vencidas: number }
type Mes = { mes: string; entradas: string; saidas: string }
type Resumo = {
  mes: string; recebido: string; recebido_vendas: string; recebido_outras: string; pago: string; resultado: string
  a_receber: Aberto; a_pagar: Aberto; notas_devidas: { total: string; quantidade: number }; adiantamentos: { total: string; quantidade: number }
  categorias: { categoria: string; total: string }[]; historico: Mes[]
}
const nomeMes = (m: string, curto = false) => new Date(`${m}-15T12:00`).toLocaleDateString('pt-BR', curto ? { month: 'short' } : { month: 'long', year: 'numeric' }).replace('.', '')
function somarMes(m: string, n: number) {
  const [a, b] = m.split('-').map(Number)
  const d = new Date(Date.UTC(a, b - 1 + n, 1))
  return d.toISOString().slice(0, 7)
}

export default function Financeiro() {
  const [mes, setMes] = useState(() => hoje().slice(0, 7))
  const [r, setR] = useState<Resumo | null>(null)
  const [lista, setLista] = useState<Lancamento[]>([])
  const [erros, setErros] = useState<string[]>([])
  const [editando, setEditando] = useState<Partial<Lancamento> | null>(null)

  const [aba, setAba] = useState<'resumo' | 'extrato'>('resumo')
  const [banco, setBanco] = useState<ContaBanco | null>(null)

  const carregar = useCallback(() => {
    api.get('/banco').then(setBanco).catch(() => {})
    Promise.all([api.get(`/financeiro/resumo?mes=${mes}`), api.get(`/lancamentos?mes=${mes}`)])
      .then(([a, b]) => { setR(a); setLista(b); setErros([]) }).catch((ex) => setErros(mensagens(ex)))
  }, [mes])
  useEffect(carregar, [carregar])

  async function pagar(x: Lancamento) {
    try { await api.post(`/lancamentos/${x.id}/pago`, { data: x.pago_em ? null : hoje() }); carregar() } catch (ex) { setErros(mensagens(ex)) }
  }
  const novo = (tipo: 'despesa' | 'receita') => setEditando({ tipo, categoria: '', vencimento: mes === hoje().slice(0, 7) ? hoje() : `${mes}-01` })

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-4">
        <Titulo sub="O que entrou, o que saiu e o que falta receber e pagar.">Financeiro</Titulo>
        <div className="mb-6 flex flex-wrap gap-2">
          <Botao tipo="secundario" onClick={() => novo('receita')}><Plus className="h-4 w-4" />Outra receita</Botao>
          <Botao onClick={() => novo('despesa')}><Plus className="h-4 w-4" strokeWidth={2.5} />Nova despesa</Botao>
        </div>
      </div>
      <div className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-3">
      <div className="flex items-center gap-1">
        <button aria-label="Mês anterior" onClick={() => setMes(somarMes(mes, -1))} className="flex h-9 w-9 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-200/60"><ChevronLeft className="h-5 w-5" /></button>
        <span className="min-w-40 text-center font-semibold text-slate-900 first-letter:uppercase inline-block">{nomeMes(mes)}</span>
        <button aria-label="Próximo mês" onClick={() => setMes(somarMes(mes, 1))} className="flex h-9 w-9 items-center justify-center rounded-xl text-slate-500 hover:bg-slate-200/60"><ChevronRight className="h-5 w-5" /></button>
      </div>
      {banco?.conectado && (
        <div className="flex gap-2">
          {([['resumo', 'Resumo'], ['extrato', `Extrato do Inter${banco.a_identificar ? ` (${banco.a_identificar})` : ''}`]] as const).map(([k, t]) => (
            <button key={k} onClick={() => setAba(k)} aria-pressed={aba === k}
              className={`h-9 rounded-full px-3.5 text-sm font-medium transition ${aba === k ? 'bg-slate-900 text-white' : 'border border-slate-200 bg-white text-slate-600 hover:border-slate-300'}`}>{t}</button>
          ))}
        </div>
      )}
      </div>
      <Erros lista={erros} />
      {aba === 'extrato' && banco?.conectado ? <Extrato mes={mes} banco={banco} mudou={carregar} /> : !r ? !erros.length && <p className="text-slate-500">Carregando…</p> : (
        <div className="space-y-4">
          {banco && !banco.conectado && <Aviso>Conecte a conta do Banco Inter para emitir boletos e ver o extrato aqui. <Link className="font-semibold underline" to="/empresa#inter">Conectar</Link></Aviso>}
          {banco?.conectado && banco.a_identificar > 0 && (
            <Aviso>{banco.a_identificar === 1 ? '1 movimento' : `${banco.a_identificar} movimentos`} do extrato fora do resumo, à espera de identificação. <button className="font-semibold underline" onClick={() => setAba('extrato')}>Identificar</button></Aviso>
          )}
          {r.notas_devidas.quantidade > 0 && (
            <Aviso tipo="atencao">{r.notas_devidas.quantidade} venda(s) com serviço prestado e sem nota, somando {reais(r.notas_devidas.total)}. A nota já é devida. <Link className="font-semibold underline" to="/vendas">Ver vendas</Link></Aviso>
          )}
          {r.adiantamentos.quantidade > 0 && (
            <Aviso>{r.adiantamentos.quantidade} venda(s) paga(s) antes do serviço, somando {reais(r.adiantamentos.total)}. Marque o serviço como prestado para emitir a nota.</Aviso>
          )}
          <div className="grid grid-cols-2 gap-3 md:gap-4 lg:grid-cols-5">
            <Numero titulo="Entrou" valor={r.recebido} sub={Number(r.recebido_outras) ? `${reais(r.recebido_vendas)} de vendas` : undefined} />
            <Numero titulo="Saiu" valor={r.pago} />
            <Numero className="col-span-2 lg:col-span-1" titulo="Resultado do mês" valor={r.resultado} negativo={Number(r.resultado) < 0} />
            <Numero titulo="A receber" valor={r.a_receber.total} sub="até o fim do mês" alerta={r.a_receber.vencidas ? `${reais(r.a_receber.vencido)} vencido` : undefined} />
            <Numero titulo="A pagar" valor={r.a_pagar.total} sub="até o fim do mês" alerta={r.a_pagar.vencidas ? `${reais(r.a_pagar.vencido)} vencido` : undefined} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Historico meses={r.historico} />
            <Cartao>
              <h2 className="mb-4 font-semibold text-slate-900">Despesas pagas por categoria</h2>
              {!r.categorias.length ? <p className="text-sm text-slate-500">Nenhuma despesa paga neste mês.</p> : (
                <ul className="space-y-3">
                  {r.categorias.map((c) => (
                    <li key={c.categoria} className="text-sm">
                      <div className="mb-1 flex justify-between gap-3"><span className="truncate">{c.categoria}</span><span className="numeros font-medium">{reais(c.total)}</span></div>
                      <div className="h-2 rounded bg-slate-100"><div className="h-2 rounded bg-slate-500" style={{ width: `${(Number(c.total) / Number(r.categorias[0].total)) * 100}%` }} /></div>
                    </li>
                  ))}
                </ul>
              )}
            </Cartao>
          </div>
          <Lista titulo="Despesas" vazio="Nenhuma despesa neste mês." itens={lista.filter((x) => x.tipo === 'despesa')} abrir={setEditando} pagar={pagar} />
          <Lista titulo="Outras receitas" vazio="Nenhuma. As vendas de serviço ficam em Vendas." itens={lista.filter((x) => x.tipo === 'receita')} abrir={setEditando} pagar={pagar} />
          <p className="text-xs text-slate-500">Controle gerencial: não substitui a contabilidade nem o cálculo dos impostos, que um contador habilitado deve confirmar.</p>
        </div>
      )}
      {editando && <FormLancamento inicial={editando} fechar={() => setEditando(null)} salvo={() => { setEditando(null); carregar() }} />}
    </>
  )
}

function Numero({ titulo, valor, sub, alerta, negativo, className = '' }: { titulo: string; valor: string; sub?: string; alerta?: string; negativo?: boolean; className?: string }) {
  return (
    <Cartao className={`p-4 ${className}`}>
      <div className="text-[0.8rem] font-medium text-slate-500">{titulo}</div>
      <div className={`numeros mt-1 text-lg font-semibold tracking-tight md:text-xl ${negativo ? 'text-red-700' : 'text-slate-900'}`}>{reais(valor)}</div>
      {sub && <div className="mt-0.5 text-xs text-slate-500">{sub}</div>}
      {alerta && <div className="mt-0.5 text-xs font-medium text-red-700">{alerta}</div>}
    </Cartao>
  )
}

const ENTRADA = '#059669', SAIDA = '#6366f1'
function Historico({ meses }: { meses: Mes[] }) {
  const [foco, setFoco] = useState<string | null>(null)
  const maior = Math.max(1, ...meses.flatMap((m) => [Number(m.entradas), Number(m.saidas)]))
  const m = meses.find((x) => x.mes === foco) ?? meses[meses.length - 1]
  return (
    <Cartao>
      <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-slate-900">Últimos 6 meses</h2>
        <div className="flex gap-4 text-xs text-slate-600">
          {([['Entrou', ENTRADA], ['Saiu', SAIDA]] as const).map(([t, c]) => <span key={t} className="inline-flex items-center gap-1.5"><span className="h-2.5 w-2.5 rounded-sm" style={{ background: c }} />{t}</span>)}
        </div>
      </div>
      <p className="numeros mb-4 text-xs text-slate-500" aria-live="polite"><span className="inline-block first-letter:uppercase">{nomeMes(m.mes)}</span>: entrou {reais(m.entradas)}, saiu {reais(m.saidas)}</p>
      <div className="grid grid-cols-6 border-b border-slate-200">
        {meses.map((x) => (
          <button key={x.mes} type="button" aria-label={`${nomeMes(x.mes)}: entrou ${reais(x.entradas)}, saiu ${reais(x.saidas)}`}
            onMouseEnter={() => setFoco(x.mes)} onMouseLeave={() => setFoco(null)} onFocus={() => setFoco(x.mes)} onBlur={() => setFoco(null)} onClick={() => setFoco(x.mes)}
            className={`flex h-40 items-end justify-center gap-0.5 rounded-t-lg ${x.mes === foco ? 'bg-slate-100' : ''}`}>
            {([[x.entradas, ENTRADA], [x.saidas, SAIDA]] as const).map(([v, c]) => (
              <span key={c} className="w-4 rounded-t" style={{ background: c, height: Number(v) ? `max(2px, ${(Number(v) / maior) * 95}%)` : 0 }} />
            ))}
          </button>
        ))}
      </div>
      <div className="mt-2 grid grid-cols-6 text-center text-xs text-slate-500">{meses.map((x) => <span key={x.mes}>{nomeMes(x.mes, true)}</span>)}</div>
    </Cartao>
  )
}

function Lista({ titulo, vazio, itens, abrir, pagar }: { titulo: string; vazio: string; itens: Lancamento[]; abrir: (x: Lancamento) => void; pagar: (x: Lancamento) => void }) {
  return (
    <Cartao className="overflow-hidden p-0">
      <h2 className="px-5 pb-3 pt-5 font-semibold text-slate-900">{titulo}</h2>
      {!itens.length ? <p className="px-5 pb-5 text-sm text-slate-500">{vazio}</p> : (
        <ul className="divide-y divide-slate-100 border-t border-slate-100">
          {itens.map((x) => (
            <li key={x.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-3.5">
              <button onClick={() => abrir(x)} className="min-w-0 flex-1 basis-48 text-left">
                <div className="truncate text-sm font-medium text-slate-900 hover:underline">{x.descricao}</div>
                <div className="truncate text-xs text-slate-500">{x.categoria}{x.pessoa ? ` · ${x.pessoa}` : ''} · {x.pago_em ? `${x.tipo === 'despesa' ? 'paga' : 'recebida'} em ${data(x.pago_em)}` : `vence em ${data(x.vencimento)}`}</div>
              </button>
              <Etiqueta s={x.situacao} texto={x.tipo === 'despesa' ? undefined : x.situacao === 'pago' ? 'Recebida' : x.situacao === 'aberto' ? 'A receber' : undefined} />
              <span className="numeros ml-auto text-sm font-semibold sm:w-28 sm:text-right">{reais(x.valor)}</span>
              <button onClick={() => pagar(x)} className="w-24 text-right text-sm font-semibold text-emerald-700 hover:underline">{x.pago_em ? 'Desfazer' : x.tipo === 'despesa' ? 'Paguei hoje' : 'Recebi hoje'}</button>
            </li>
          ))}
        </ul>
      )}
    </Cartao>
  )
}

function FormLancamento({ inicial, fechar, salvo }: { inicial: Partial<Lancamento>; fechar: () => void; salvo: () => void }) {
  const [f, setF] = useState<Partial<Lancamento>>({ ...inicial, valor: formatarNumero(inicial.valor) })
  const [repetir, setRepetir] = useState(1)
  const [erros, setErros] = useState<string[]>([])
  const [ocupado, setOcupado] = useState(false)
  const despesa = f.tipo === 'despesa'
  const set = (k: keyof Lancamento) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value })
  async function agir(acao: () => Promise<unknown>) {
    setErros([]); setOcupado(true)
    try { await acao(); salvo() } catch (ex) { setErros(mensagens(ex)) } finally { setOcupado(false) }
  }
  function salvar(e: React.FormEvent) {
    e.preventDefault()
    const corpo = { tipo: f.tipo, descricao: f.descricao, categoria: f.categoria, pessoa: f.pessoa, valor: paraNumero(f.valor), vencimento: f.vencimento, pago_em: f.pago_em, observacao: f.observacao }
    agir(() => f.id ? api.put(`/lancamentos/${f.id}`, corpo) : api.post('/lancamentos', { ...corpo, repetir }))
  }
  return (
    <Janela titulo={f.id ? (despesa ? 'Editar despesa' : 'Editar receita') : despesa ? 'Nova despesa' : 'Outra receita'} aberta fechar={fechar}>
      {!despesa && !f.id && <div className="mb-4"><Aviso>Vendeu um serviço? Registre em <Link className="underline" to="/vendas">Vendas</Link>, porque ele precisa de nota.</Aviso></div>}
      {f.no_extrato && <div className="mb-4"><Aviso>Ligado ao extrato do banco: o valor e a data de pagamento estão travados. Para mudar, clique em Desfazer na lista.</Aviso></div>}
      <form onSubmit={salvar} className="grid gap-4 sm:grid-cols-6">
        <Campo className="sm:col-span-4" rotulo="Descrição" required minLength={2} maxLength={200} value={f.descricao ?? ''} onChange={set('descricao')} />
        <CampoNumero className="sm:col-span-2" rotulo="Valor" required disabled={f.no_extrato} unidade="R$" valor={f.valor ?? ''} mudar={(v) => setF((x) => ({ ...x, valor: v }))} />
        <Escolha className="sm:col-span-3" rotulo="Categoria" required value={f.categoria ?? ''} onChange={set('categoria')} opcoes={[['', 'Escolha'], ...CATEGORIAS[f.tipo ?? 'despesa'].map((c) => [c, c] as [string, string])]} />
        <Campo className="sm:col-span-3" rotulo={despesa ? 'Fornecedor' : 'De quem'} maxLength={200} value={f.pessoa ?? ''} onChange={set('pessoa')} />
        <Campo className="sm:col-span-3" rotulo="Vencimento" type="date" required value={f.vencimento ?? ''} onChange={set('vencimento')} />
        <Campo className="sm:col-span-3" rotulo={despesa ? 'Paga em' : 'Recebida em'} type="date" max={hoje()} disabled={f.no_extrato} value={f.pago_em ?? ''} onChange={set('pago_em')} ajuda="Vazio se ainda está em aberto." />
        {!f.id && (
          <Escolha className="sm:col-span-6" rotulo="Repetir todo mês" value={repetir} onChange={(e) => setRepetir(Number(e.target.value))}
            opcoes={[[1, 'Não repetir'], [3, 'Por 3 meses'], [6, 'Por 6 meses'], [12, 'Por 12 meses'], [24, 'Por 24 meses']]} />
        )}
        <Campo className="sm:col-span-6" rotulo="Observação" maxLength={500} value={f.observacao ?? ''} onChange={set('observacao')} />
        <div className="sm:col-span-6"><Erros lista={erros} /></div>
        <div className="flex justify-between border-t border-slate-100 pt-4 sm:col-span-6">
          {f.id ? <Botao type="button" tipo="perigo" disabled={ocupado} onClick={async () => { if (await confirmar({ titulo: 'Excluir este lançamento?', acao: 'Excluir', perigo: true })) agir(() => api.del(`/lancamentos/${f.id}`)) }}>Excluir</Botao> : <span />}
          <Botao carregando={ocupado}>Salvar</Botao>
        </div>
      </form>
    </Janela>
  )
}
