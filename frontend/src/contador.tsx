// Contador da empresa: convite (lado da empresa) e conferência dos códigos de cada serviço (lado do contador).
import { useEffect, useState } from 'react'
import { BadgeCheck, UserRoundCheck } from 'lucide-react'
import { api, data, documento, formatarNumero, mensagens, type Conferencia, type Servico } from './api'
import { useCodigos, useRelacao, type IndOp } from './codigos'
import { confirmar } from './confirmar'
import { Aviso, Botao, Campo, Cartao, Erros, Janela } from './ui'

// ---------------------------------------------------------------- lado da empresa
type Acesso = {
  contadores: { id: number; nome: string; email: string; crc: string | null; desde: string }[]
  convites: { id: number; email: string; expira_em: string; vencido: boolean }[]
}

export function MeuContador({ financeiro }: { financeiro: boolean }) {
  const [a, setA] = useState<Acesso | null>(null)
  const [email, setEmail] = useState('')
  const [enviado, setEnviado] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  const carregar = () => api.get('/contador').then(setA)
  useEffect(() => { carregar().catch(() => {}) }, [])

  async function agir(acao: () => Promise<unknown>) {
    setErros([]); setCarregando(true)
    try { await acao(); await carregar(); return true }
    catch (ex) { setErros(mensagens(ex)); return false }
    finally { setCarregando(false) }
  }
  async function convidar(para: string) {
    setEnviado('')
    if (await agir(() => api.post('/contador/convites', { email: para }))) { setEnviado(para); setEmail('') }
  }
  async function tirar(c: Acesso['contadores'][number]) {
    if (await confirmar({ titulo: `Tirar o acesso de ${c.nome}?`, texto: 'As conferências já feitas continuam no histórico. Você pode convidar de novo quando quiser.', acao: 'Tirar acesso', perigo: true }))
      await agir(() => api.del(`/contador/${c.id}`))
  }
  if (!a) return null

  return (
    <Cartao id="contador" className="mt-6 scroll-mt-20">
      <div className="mb-5 flex items-start gap-3">
        <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600"><UserRoundCheck className="h-5 w-5" /></span>
        <div className="pt-0.5">
          <h2 className="font-semibold text-slate-900">Meu contador</h2>
          <p className="mt-0.5 text-sm text-slate-500">Convide seu contador para confirmar os códigos fiscais de cada serviço. Ele vê notas, clientes e serviços{financeiro ? ', vendas, financeiro e extrato do banco' : ''}, sem poder mudar nada nem usar o certificado para emitir. É grátis.</p>
        </div>
      </div>
      {(a.contadores.length > 0 || a.convites.length > 0) && (
        <ul className="mb-5 divide-y divide-slate-100 rounded-xl border border-slate-200">
          {a.contadores.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
              <div className="min-w-0"><div className="font-medium text-slate-900">{c.nome}</div>
                <div className="break-all text-xs text-slate-500">{c.email}{c.crc ? ` · CRC ${c.crc} (informado por ele)` : ''} · desde {data(c.desde)}</div></div>
              <Botao type="button" tipo="secundario" disabled={carregando} onClick={() => tirar(c)}>Tirar acesso</Botao>
            </li>
          ))}
          {a.convites.map((c) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
              <div className="min-w-0"><div className="break-all font-medium text-slate-900">{c.email}</div>
                <div className="text-xs text-slate-500">{c.vencido ? 'Convite vencido' : `Convite enviado, vale até ${data(c.expira_em)}`}</div></div>
              <div className="flex gap-2">
                <Botao type="button" tipo="secundario" disabled={carregando} onClick={() => convidar(c.email)}>Enviar de novo</Botao>
                <Botao type="button" tipo="secundario" disabled={carregando} onClick={() => agir(() => api.del(`/contador/convites/${c.id}`))}>Cancelar</Botao>
              </div>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={(e) => { e.preventDefault(); convidar(email) }} className="flex flex-col gap-3 sm:flex-row sm:items-end">
        <Campo className="flex-1" rotulo="E-mail do contador" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        <Botao className="h-11" carregando={carregando}>Enviar convite</Botao>
      </form>
      <div className="mt-3 space-y-3 empty:hidden">
        {enviado && <Aviso tipo="ok">Convite enviado para <b className="break-all">{enviado}</b>. Ele vale por 7 dias. Se não chegar, peça para conferir a caixa de spam.</Aviso>}
        <Erros lista={erros} />
      </div>
    </Cartao>
  )
}

/** O próprio contador deixa de acompanhar a empresa. */
export function DeixarEmpresa() {
  const [erros, setErros] = useState<string[]>([])
  async function sair() {
    if (!await confirmar({ titulo: 'Deixar de acompanhar esta empresa?', texto: 'Você perde o acesso a ela. Para voltar, a empresa precisa mandar outro convite.', acao: 'Deixar de acompanhar', perigo: true })) return
    try { await api.del('/contador/eu'); window.location.href = '/' } catch (ex) { setErros(mensagens(ex)) }
  }
  return (
    <div className="mt-6 space-y-3">
      <Botao type="button" tipo="secundario" onClick={sair}>Deixar de acompanhar esta empresa</Botao>
      <Erros lista={erros} />
    </div>
  )
}

// ---------------------------------------------------------------- conferência
const quem = (c: Conferencia) => `${c.nome}${c.crc ? `, CRC ${c.crc}` : ''}`

export function SeloConferencia({ c, contador }: { c?: Conferencia | null; contador: boolean }) {
  if (!c) return null
  if (c.situacao === 'conferido') return (
    <div className="mt-1 flex items-start gap-1 text-xs font-medium text-emerald-700"><BadgeCheck className="mt-px h-3.5 w-3.5 shrink-0" />
      <span>Conferido pelo contador em {data(c.em!)} ({quem(c)})</span></div>
  )
  if (c.situacao === 'corrigir') return <div className="mt-1 break-words text-xs font-medium text-amber-800">{contador ? 'Você pediu correção' : 'O contador pediu correção'}: {c.observacao}</div>
  if (c.situacao === 'rever') return <div className="mt-1 text-xs font-medium text-amber-800">Falta conferir de novo. {c.motivo}</div>
  return contador ? <div className="mt-1 text-xs font-medium text-amber-800">Falta conferir</div> : null
}

type Regime = { op_simples: number; reg_ap_trib_sn?: number | null; apuracao_lucro?: string | null; cnpj: string; razao_social: string }
function textoRegime(e: Regime) {
  if (e.op_simples === 2) return 'MEI'
  if (e.op_simples === 1) return e.apuracao_lucro === 'real' ? 'Lucro real' : 'Lucro presumido'
  return `Simples Nacional, ${({ 1: 'tudo pelo DAS', 2: 'ISS por fora', 3: 'federais e ISS por fora' } as Record<number, string>)[e.reg_ap_trib_sn ?? 1]}`
}
const ISS: Record<number, string> = { 1: 'Operação tributável', 2: 'Imunidade', 3: 'Exportação de serviço', 4: 'Não incidência' }
const RETENCAO: Record<number, string> = { 1: 'não retido', 2: 'retido pelo tomador', 3: 'retido pelo intermediário' }

export function ConferirServico({ servico: s, fechar, salvo }: { servico: Servico; fechar: () => void; salvo: () => void }) {
  const codigos = useCodigos()
  const relacao = useRelacao(s.cod_trib_nac)
  const [indOps, setIndOps] = useState<IndOp[]>([])
  const [empresa, setEmpresa] = useState<Regime | null>(null)
  const [recado, setRecado] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [enviando, setEnviando] = useState('')
  useEffect(() => {
    api.get('/cindop').then(setIndOps).catch(() => {})
    api.get('/empresa').then(setEmpresa).catch(() => {})
  }, [])
  const doNbs = relacao?.find((r) => r.nbs === s.cod_nbs)
  const nome = (lista: [string, string][] | undefined, cod?: string | null) => lista?.find(([c]) => c === cod)?.[1]
  // só diz que está fora quando a tabela oficial traz alguma indicação para comparar
  const fora = (cod: string | null | undefined, indicados?: string[]) => !!cod && !!indicados?.length && !indicados.includes(cod)
  const pct = (v?: string | null) => v ? `${formatarNumero(v)}%` : null

  const linhas: [string, string | null | undefined, string | undefined, boolean?][] = [
    ['Tributação nacional', s.cod_trib_nac, nome(codigos?.servicos, s.cod_trib_nac)],
    ['NBS', s.cod_nbs, nome(codigos?.nbs, s.cod_nbs), fora(s.cod_nbs, relacao?.map((r) => r.nbs))],
    ['ISS', ISS[s.trib_issqn], [RETENCAO[s.tp_ret_issqn], pct(s.aliquota_iss) && `alíquota ${pct(s.aliquota_iss)}`].filter(Boolean).join(', ')],
    ['PIS/COFINS', s.piscofins_cst ? `CST ${s.piscofins_cst}` : null, [pct(s.aliq_pis) && `PIS ${pct(s.aliq_pis)}`, pct(s.aliq_cofins) && `COFINS ${pct(s.aliq_cofins)}`].filter(Boolean).join(', ')],
    ['IBS/CBS (cClassTrib)', s.ibscbs_c_class_trib, nome(codigos?.classes, s.ibscbs_c_class_trib), fora(s.ibscbs_c_class_trib, doNbs?.classes)],
    ['Indicador de operação (cIndOp)', s.ibscbs_c_ind_op, indOps.find((i) => i.codigo === s.ibscbs_c_ind_op)?.tipo,
      Number(s.trib_issqn) !== 3 && fora(s.ibscbs_c_ind_op, doNbs?.indops)],
  ]
  const aprox = [['federais', s.p_trib_fed], ['estaduais', s.p_trib_est], ['municipais', s.p_trib_mun]].filter(([, v]) => v).map(([t, v]) => `${t} ${pct(v)}`).join(', ')
  if (aprox) linhas.push(['Tributos aproximados', aprox, undefined])

  async function responder(resultado: 'conferido' | 'corrigir') {
    if (resultado === 'corrigir' && !recado.trim()) return setErros(['Escreva o que a empresa precisa corrigir.'])
    setErros([]); setEnviando(resultado)
    try {
      await api.post(`/servicos/${s.id}/conferencia`, { resultado, impressao: s.conferencia!.impressao, observacao: recado || null })
      salvo()
    } catch (ex) { setErros(mensagens(ex)) } finally { setEnviando('') }
  }

  return (
    <Janela titulo="Conferir os códigos do serviço" aberta fechar={fechar}>
      <div className="space-y-4 text-sm">
        <div>
          <div className="break-words font-semibold text-slate-900">{s.nome}</div>
          <p className="mt-0.5 whitespace-pre-line break-words text-slate-600">{s.descricao}</p>
          {empresa && <p className="mt-1 text-xs text-slate-500">{empresa.razao_social}, {documento(empresa.cnpj)}. {textoRegime(empresa)}.</p>}
        </div>
        {s.conferencia?.situacao !== 'sem' && <SeloConferencia c={s.conferencia} contador />}
        <dl className="divide-y divide-slate-200/70 rounded-xl bg-slate-50 px-4">
          {linhas.map(([titulo, valor, texto, naoIndicado]) => (
            <div key={titulo} className="grid gap-x-4 py-2.5 sm:grid-cols-3">
              <dt className="text-slate-500">{titulo}</dt>
              <dd className="sm:col-span-2"><span className="numeros font-medium text-slate-900">{valor || 'Não informado'}</span>
                {texto && <span className="block text-xs text-slate-600">{texto}</span>}
                {naoIndicado && <span className="block text-xs font-medium text-amber-800">Fora do que a tabela oficial indica para este serviço.</span>}</dd>
            </div>
          ))}
        </dl>
        {!!s.pendencias?.length && <Aviso tipo="atencao">Falta completar: {s.pendencias.map((p) => p.titulo).join(', ')}.</Aviso>}
        {s.avisos_codigos?.map((x) => <Aviso key={x} tipo="atencao">{x}</Aviso>)}
        <label className="block">
          <span className="mb-1.5 block text-[0.8rem] font-medium text-slate-600">Recado para a empresa (obrigatório ao pedir correção)</span>
          <textarea rows={3} maxLength={500} value={recado} onChange={(e) => setRecado(e.target.value)} placeholder="Ex.: usar o código 010701 e o NBS 115022000"
            className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
        </label>
        <p className="text-xs text-slate-500">Sua resposta fica registrada com nome, CRC e data, e vale para os dados acima. Se eles ou a tabela oficial mudarem, o Drux pede nova conferência.</p>
        <Erros lista={erros} />
        <div className="flex flex-wrap justify-end gap-2 border-t border-slate-100 pt-4">
          <Botao type="button" tipo="secundario" disabled={!!enviando} carregando={enviando === 'corrigir'} onClick={() => responder('corrigir')}>Pedir correção</Botao>
          <Botao type="button" disabled={!!enviando} carregando={enviando === 'conferido'} onClick={() => responder('conferido')}>Confirmar códigos</Botao>
        </div>
      </div>
    </Janela>
  )
}
