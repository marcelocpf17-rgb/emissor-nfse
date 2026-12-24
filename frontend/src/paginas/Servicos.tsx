import { InfoAliquotaIss, issPelaCidade, useAliquotaIss } from '../iss'
import { Briefcase, ChevronRight, FileUp, Plus } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, ErroApi, formatarNumero, paraNumero, reais, type Servico } from '../api'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Janela, LegendaObrigatorio, Rotulo, Titulo, Vazio } from '../ui'

const NUM_EXTRA = ['aliq_pis', 'aliq_cofins', 'p_trib_fed', 'p_trib_est', 'p_trib_mun'] as const
// Sugestão de PIS/COFINS fora do Simples: presumido = cumulativo, real = não cumulativo
const ALIQ_SUGERIDA: Record<string, [string, string]> = { presumido: ['0,65', '3,00'], real: ['1,65', '7,60'] }
const VAZIO: Partial<Servico> = { nome: '', descricao: '', cod_trib_nac: '', cod_nbs: '', valor_padrao: '', trib_issqn: 1, tp_ret_issqn: 1, aliquota_iss: '', piscofins_cst: '00', tp_ret_piscofins: 0 }

type IndOp = { codigo: string; tipo: string; caracteristica: string; local: string; base_legal: string; observacao: string; incidencia: string }
const CST_SEM_INDOP = ['400', '410', '820']   // sem tributação de IBS/CBS: o portal recusa o cIndOp (E0859)

export default function Servicos() {
  const [lista, setLista] = useState<Servico[] | null>(null)
  const [editando, setEditando] = useState<Partial<Servico> | null>(null)
  const carregar = () => api.get('/servicos').then(setLista).catch(() => setLista([]))
  useEffect(() => { carregar() }, [])

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-4">
        <Titulo sub="Cadastre uma vez com os códigos fiscais; depois é só escolher na hora de emitir.">Serviços</Titulo>
        <div className="mb-6 flex flex-wrap items-start gap-2">
          <ImportarXml aoLer={(s) => setEditando({ ...VAZIO, ...s })} />
          <Botao onClick={() => setEditando({ ...VAZIO })}><Plus className="h-4 w-4" strokeWidth={2.5} />Novo serviço</Botao>
        </div>
      </div>
      {lista === null ? <p className="text-slate-500">Carregando…</p> : !lista.length ? <Vazio>Nenhum serviço cadastrado.</Vazio> : (
        <Cartao className="divide-y divide-slate-100 overflow-hidden p-0">
          {lista.map((s) => (
            <button key={s.id} onClick={() => setEditando(s)} className="flex w-full items-center gap-4 px-5 py-4 text-left transition hover:bg-emerald-50/40">
              <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-500"><Briefcase className="h-[18px] w-[18px]" /></span>
              <div className="min-w-0 flex-1"><div className="truncate font-medium text-slate-900">{s.nome}</div><div className="text-xs text-slate-500">Código {s.cod_trib_nac}{s.cod_nbs ? ` · NBS ${s.cod_nbs}` : ''}{s.ibscbs_cst ? ' · IBS/CBS' : ''}</div>
                {!!s.pendencias?.length && <div className="mt-1 inline-flex rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-600/25">Falta completar: {s.pendencias.map((p) => p.titulo).join(', ')}</div>}</div>
              <span className="numeros shrink-0 text-sm font-semibold text-slate-700">{s.valor_padrao ? reais(s.valor_padrao) : ''}</span><ChevronRight className="h-4 w-4 shrink-0 text-slate-300" />
            </button>
          ))}
        </Cartao>
      )}
      {editando && <FormServico inicial={editando} fechar={() => setEditando(null)} salvo={() => { setEditando(null); carregar() }} />}
    </>
  )
}

function FormServico({ inicial, fechar, salvo }: { inicial: Partial<Servico>; fechar: () => void; salvo: () => void }) {
  const [f, setF] = useState<Partial<Servico>>({ ...inicial, valor_padrao: formatarNumero(inicial.valor_padrao), aliquota_iss: formatarNumero(inicial.aliquota_iss),
    ...Object.fromEntries(NUM_EXTRA.map((k) => [k, formatarNumero(inicial[k])])) })
  const [foraSimples, setForaSimples] = useState(NUM_EXTRA.some((k) => inicial[k]))
  const [issCidade, setIssCidade] = useState<boolean | null>(null)
  const [apuracao, setApuracao] = useState<string | null>(null)
  useEffect(() => {
    api.get('/empresa').then((e) => {
      setIssCidade(issPelaCidade(e))
      if (Number(e?.op_simples) !== 1) return
      const tipo = e.apuracao_lucro || 'presumido'
      setApuracao(tipo)
      if (inicial.id) return
      // serviço novo de empresa fora do Simples: já abre com PIS/COFINS próprios e as alíquotas sugeridas
      const [pis, cofins] = ALIQ_SUGERIDA[tipo]
      setForaSimples(true)
      setF((x) => ({ ...x, piscofins_cst: x.piscofins_cst && x.piscofins_cst !== '00' ? x.piscofins_cst : '01',
        aliq_pis: x.aliq_pis || pis, aliq_cofins: x.aliq_cofins || cofins }))
    }).catch(() => {})
  }, [inicial.id])
  const [indOps, setIndOps] = useState<IndOp[]>([])
  useEffect(() => { api.get('/cindop').then(setIndOps).catch(() => {}) }, [])
  const consultaIss = useAliquotaIss(/^\d{6}$/.test(f.cod_trib_nac ?? '') ? { cod_trib_nac: f.cod_trib_nac, trib_issqn: f.trib_issqn, tp_ret_issqn: f.tp_ret_issqn } : null)
  const iss = consultaIss.iss
  // presumido/real: preenche com a alíquota da cidade, sem trocar a que a pessoa digitou
  const sugerida = issCidade && iss?.aliquota ? formatarNumero(iss.aliquota) : ''
  const preenchida = useRef('')
  useEffect(() => {
    if (!sugerida) return
    setF((x) => !x.aliquota_iss || x.aliquota_iss === preenchida.current ? { ...x, aliquota_iss: sugerida } : x)
    return () => { preenchida.current = sugerida }
  }, [sugerida])
  const difere = !!sugerida && !!f.aliquota_iss && paraNumero(f.aliquota_iss) !== paraNumero(sugerida)
  const semIndOp = CST_SEM_INDOP.includes(f.ibscbs_cst ?? '')
  const indOp = indOps.find((i) => i.codigo === f.ibscbs_c_ind_op)
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  const [comIbs, setComIbs] = useState(!inicial.id || !!inicial.ibscbs_cst || !!inicial.pendencias?.some((p) => p.campo === 'ibscbs'))
  const set = (k: keyof Servico) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value })

  async function salvar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setCarregando(true)
    const { id, ...d } = f
    const dados = {
      ...d, valor_padrao: paraNumero(d.valor_padrao), aliquota_iss: paraNumero(d.aliquota_iss),
      ...Object.fromEntries(NUM_EXTRA.map((k) => [k, d[k] ? paraNumero(d[k]) : null])),
      trib_issqn: Number(d.trib_issqn), tp_ret_issqn: Number(d.tp_ret_issqn), tp_ret_piscofins: Number(d.tp_ret_piscofins),
      piscofins_cst: d.piscofins_cst || null,
      ...(semIndOp ? { ibscbs_c_ind_op: null } : {}),
      ...(comIbs ? {} : { ibscbs_c_ind_op: null, ibscbs_cst: null, ibscbs_c_class_trib: null }),
    }
    try {
      if (id) await api.put(`/servicos/${id}`, dados)
      else await api.post('/servicos', dados)
      salvo()
    } catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }

  return (
    <Janela titulo={f.id ? 'Editar serviço' : 'Novo serviço'} aberta fechar={fechar}>
      <form onSubmit={salvar} className="grid gap-4 sm:grid-cols-6">
        <Campo className="sm:col-span-4" rotulo="Nome curto (só para você)" placeholder="Ex.: Consultoria mensal" required value={f.nome ?? ''} onChange={set('nome')} />
        <CampoNumero className="sm:col-span-2" rotulo="Valor padrão" unidade="R$" valor={f.valor_padrao ?? ''} mudar={(v) => setF({ ...f, valor_padrao: v })} />
        <label className="block sm:col-span-6">
          <Rotulo texto="Descrição que vai na nota" obrigatorio />
          <textarea rows={2} required value={f.descricao ?? ''} onChange={set('descricao')} className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
        </label>
        <div className="sm:col-span-6"><Aviso>Os códigos fiscais abaixo devem ser confirmados com o seu contador. Eles definem como o serviço é tributado.</Aviso></div>
        <Campo className="sm:col-span-3" rotulo="Código de tributação nacional" placeholder="Ex.: 010302" required pattern="\d{6}" maxLength={6}
          ajuda="Item da LC 116 em 6 dígitos (item, subitem e desdobro)." value={f.cod_trib_nac ?? ''} onChange={set('cod_trib_nac')} />
        <Campo className="sm:col-span-3" rotulo="Código NBS" required={comIbs} placeholder="Ex.: 115090000" maxLength={9} value={f.cod_nbs ?? ''} onChange={set('cod_nbs')} />
        <Escolha className="sm:col-span-3" obrigatorio rotulo="ISS" value={f.trib_issqn} onChange={set('trib_issqn')}
          opcoes={[[1, 'Operação tributável'], [2, 'Imunidade'], [3, 'Exportação de serviço'], [4, 'Não incidência']]} />
        <Escolha className="sm:col-span-3" obrigatorio rotulo="Retenção do ISS" value={f.tp_ret_issqn} onChange={set('tp_ret_issqn')}
          opcoes={[[1, 'Não retido'], [2, 'Retido pelo cliente (tomador)'], [3, 'Retido pelo intermediário']]} />
        {issCidade && Number(f.trib_issqn) === 1 && (
          <CampoNumero className="sm:col-span-3" obrigatorio rotulo="Alíquota do ISS" unidade="%" valor={f.aliquota_iss ?? ''} mudar={(v) => setF({ ...f, aliquota_iss: v })}
            ajuda={difere ? `Diferente da alíquota oficial da cidade (${sugerida}%). ${iss?.editavel ? 'Confirme com seu contador.' : 'Na nota, o portal aplica a oficial.'}`
              : 'Fixa para este serviço na cidade da sua empresa. O Drux preenche; confira com seu contador.'} />
        )}
        <Escolha className="sm:col-span-3" rotulo="PIS/COFINS (CST)" value={f.piscofins_cst ?? ''} onChange={set('piscofins_cst')}
          opcoes={[['00', '00 – Nenhum (padrão no Simples)'], ['01', '01 – Tributável, alíquota básica'], ['02', '02 – Tributável, alíquota diferenciada'],
            ['06', '06 – Alíquota zero'], ['07', '07 – Isenta'], ['08', '08 – Sem incidência'], ['09', '09 – Suspensão'], ['49', '49 – Outras saídas'], ['99', '99 – Outras operações'], ['', 'Não informar']]} />
        <InfoAliquotaIss className="sm:col-span-6" {...consultaIss} />
        <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm transition hover:bg-slate-50 sm:col-span-6">
          <input type="checkbox" checked={foraSimples} onChange={(e) => setForaSimples(e.target.checked)} />
          Empresa fora do Simples: informar PIS/COFINS próprios e tributos aproximados (Lei 12.741)
        </label>
        {foraSimples && (
          <>
            <CampoNumero className="sm:col-span-3" rotulo="Alíquota do PIS" unidade="%" valor={f.aliq_pis ?? ''} mudar={(v) => setF({ ...f, aliq_pis: v })} ajuda={apuracao ? `Sugestão para lucro ${apuracao}: ${ALIQ_SUGERIDA[apuracao][0]}%.` : 'Comum: 0,65% (cumulativo) ou 1,65% (não cumulativo).'} />
            <CampoNumero className="sm:col-span-3" rotulo="Alíquota da COFINS" unidade="%" valor={f.aliq_cofins ?? ''} mudar={(v) => setF({ ...f, aliq_cofins: v })} ajuda={apuracao ? `Sugestão para lucro ${apuracao}: ${ALIQ_SUGERIDA[apuracao][1]}%.` : 'Comum: 3% (cumulativo) ou 7,6% (não cumulativo).'} />
            <CampoNumero className="sm:col-span-2" rotulo="Tributos aprox. federais" unidade="%" valor={f.p_trib_fed ?? ''} mudar={(v) => setF({ ...f, p_trib_fed: v })} />
            <CampoNumero className="sm:col-span-2" rotulo="Tributos aprox. estaduais" unidade="%" valor={f.p_trib_est ?? ''} mudar={(v) => setF({ ...f, p_trib_est: v })} />
            <CampoNumero className="sm:col-span-2" rotulo="Tributos aprox. municipais" unidade="%" valor={f.p_trib_mun ?? ''} mudar={(v) => setF({ ...f, p_trib_mun: v })} />
            <p className="text-xs text-slate-500 sm:col-span-6">Só valem para empresas não optantes do Simples. Os percentuais aproximados costumam vir da tabela do IBPT. Confirme tudo com seu contador.</p>
          </>
        )}
        <label className="flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm transition hover:bg-slate-50 sm:col-span-6">
          <input type="checkbox" checked={comIbs} onChange={(e) => setComIbs(e.target.checked)} />
          Informar IBS/CBS (reforma tributária; no Simples, obrigatório a partir de 01/03/2027)
        </label>
        {!comIbs && <div className="sm:col-span-6"><Aviso tipo="atencao">Você pode salvar sem os códigos do IBS/CBS e completar depois. Até lá, o Drux vai avisar a cada nota e, quando for obrigatório, não deixará emitir.</Aviso></div>}
        {comIbs && (
          <>
            <Campo className="sm:col-span-3" rotulo="CST" required pattern="\d{3}" maxLength={3} value={f.ibscbs_cst ?? ''} onChange={set('ibscbs_cst')} />
            <Campo className="sm:col-span-3" rotulo="cClassTrib" required pattern={`${/^\d{3}$/.test(f.ibscbs_cst ?? '') ? f.ibscbs_cst : '\\d{3}'}\\d{3}`} maxLength={6} value={f.ibscbs_c_class_trib ?? ''} onChange={set('ibscbs_c_class_trib')} ajuda="Os 3 primeiros dígitos são o CST." />
            <Escolha className="sm:col-span-6" rotulo="Indicador de operação (cIndOp)" required={!semIndOp} disabled={semIndOp}
              value={semIndOp ? '' : f.ibscbs_c_ind_op ?? ''} onChange={set('ibscbs_c_ind_op')}
              ajuda={semIndOp ? 'Com este CST não há tributação de IBS/CBS, e o indicador não vai na nota.' : undefined}
              opcoes={[['', semIndOp ? 'Não se aplica' : 'Escolha na tabela oficial'],
                ...(f.ibscbs_c_ind_op && !indOp ? [[f.ibscbs_c_ind_op, indOps.length ? `${f.ibscbs_c_ind_op} – fora da tabela oficial, escolha outro` : f.ibscbs_c_ind_op] as [string, string]] : []),
                ...indOps.map((i): [string, string] => [i.codigo, `${i.codigo} – ${i.tipo} (${i.incidencia})`])]} />
            {indOp && !semIndOp && (
              <div className="space-y-1 rounded-xl bg-slate-50 px-4 py-3 text-xs text-slate-600 sm:col-span-6">
                <p><b>Quando usar:</b> {indOp.caracteristica}</p>
                <p><b>Local do fornecimento:</b> {indOp.local}</p>
                {indOp.observacao && <p><b>Observação:</b> {indOp.observacao}</p>}
                <p>{indOp.base_legal.trim()} da LC 214/2025. Confirme o código com seu contador.</p>
              </div>
            )}
          </>
        )}
        {comIbs && !inicial.ibscbs_cst && <p className="text-xs text-slate-500 sm:col-span-6">Ainda não tem os códigos? Desmarque o IBS/CBS para salvar e complete quando o contador informar.</p>}
        <div className="sm:col-span-6"><LegendaObrigatorio /></div>
        <div className="sm:col-span-6"><Erros lista={erros} /></div>
        <div className="flex justify-between border-t border-slate-100 pt-4 sm:col-span-6">
          {f.id ? <Botao type="button" tipo="perigo" onClick={async () => { await api.del(`/servicos/${f.id}`); salvo() }}>Remover</Botao> : <span />}
          <Botao carregando={carregando}>Salvar</Botao>
        </div>
      </form>
    </Janela>
  )
}

// Lê o XML de uma nota já emitida (em outro emissor) e abre o cadastro pré-preenchido.
export function ImportarXml({ aoLer, parte = 'servico' }: { aoLer: (dados: Record<string, unknown>) => void; parte?: 'servico' | 'cliente' }) {
  const ref = useRef<HTMLInputElement>(null)
  const [erro, setErro] = useState('')
  const [carregando, setCarregando] = useState(false)
  async function ler(arq: File) {
    setErro(''); setCarregando(true)
    const fd = new FormData()
    fd.append('arquivo', arq)
    try {
      const r = await api.post('/importar-xml', fd)
      if (!r[parte]) throw new ErroApi(400, ['Este XML não traz esses dados.'])
      if (r.outro_prestador) setErro('Atenção: esta nota foi emitida por outro CNPJ. Confira os dados.')
      aoLer(r[parte])
    } catch (ex) { setErro(ex instanceof ErroApi ? ex.mensagens.join(' ') : 'Não foi possível ler o arquivo.') }
    finally { setCarregando(false); if (ref.current) ref.current.value = '' }
  }
  return (
    <div className="text-right">
      <input ref={ref} type="file" accept=".xml,text/xml" className="hidden" onChange={(e) => e.target.files?.[0] && ler(e.target.files[0])} />
      <Botao tipo="secundario" carregando={carregando} onClick={() => ref.current?.click()}
        title="Use o XML de uma nota que você já emitiu em outro sistema"><FileUp className="h-4 w-4" />Importar de um XML</Botao>
      {erro && <p className="mt-1 max-w-xs text-xs text-red-700">{erro}</p>}
    </div>
  )
}
