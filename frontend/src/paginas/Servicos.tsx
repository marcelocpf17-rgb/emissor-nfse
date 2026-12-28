import { InfoAliquotaIss, issPelaCidade, useAliquotaIss } from '../iss'
import { BuscaCodigo, FontesCodigos, useCodigos, useRelacao, type IndOp } from '../codigos'
import { Briefcase, ChevronRight, Copy, FileUp, Plus } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { combina } from '../busca'
import { CartaoMargem, PreviaMargem } from '../margem'
import { ConferirServico, SeloConferencia } from '../contador'
import { useModulos } from '../modulos'
import { api, ErroApi, formatarNumero, paraNumero, reais, type Servico } from '../api'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Janela, LegendaObrigatorio, Rotulo, Titulo, Vazio } from '../ui'

const NUM_EXTRA = ['aliq_pis', 'aliq_cofins', 'p_trib_fed', 'p_trib_est', 'p_trib_mun'] as const
// Sugestão de PIS/COFINS fora do Simples: presumido = cumulativo, real = não cumulativo
const ALIQ_SUGERIDA: Record<string, [string, string]> = { presumido: ['0,65', '3,00'], real: ['1,65', '7,60'] }
const VAZIO: Partial<Servico> = { nome: '', descricao: '', cod_trib_nac: '', cod_nbs: '', valor_padrao: '', trib_issqn: 1, tp_ret_issqn: 1, aliquota_iss: '', piscofins_cst: '00', tp_ret_piscofins: 0 }

type CodigoAuto = 'cod_nbs' | 'ibscbs_c_class_trib' | 'ibscbs_c_ind_op'
const CST_SEM_INDOP = ['400', '410', '820']   // sem tributação de IBS/CBS: o portal recusa o cIndOp (E0859)

export default function Servicos() {
  const { notas, financeiro, consulta } = useModulos()
  const [lista, setLista] = useState<Servico[] | null>(null)
  const [editando, setEditando] = useState<Partial<Servico> | null>(null)
  const [conferindo, setConferindo] = useState<Servico | null>(null)
  const [clonando, setClonando] = useState<Servico | null>(null)
  const [busca, setBusca] = useState('')
  const achados = (lista ?? []).filter((s) => combina(busca, [s.nome, s.descricao], [s.cod_trib_nac, s.cod_nbs]))
  const codigos = useCodigos()
  const carregar = () => api.get('/servicos').then(setLista).catch(() => setLista([]))
  useEffect(() => { carregar() }, [])

  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-x-4">
        <Titulo sub={consulta ? 'Confira os códigos fiscais de cada serviço. A empresa vê a sua resposta na hora.' : notas ? 'Cadastre uma vez com os códigos fiscais; depois é só escolher na hora de emitir.' : 'Cadastre uma vez; depois é só escolher na hora de vender.'}>Serviços</Titulo>
        {!consulta && <div className="mb-6 flex flex-wrap items-start gap-2">
          {notas && <ImportarXml aoLer={(s) => setEditando({ ...VAZIO, ...s })} />}
          <Botao onClick={() => setEditando({ ...VAZIO })}><Plus className="h-4 w-4" strokeWidth={2.5} />Novo serviço</Botao>
        </div>}
      </div>
      {notas && !consulta && !!lista?.length && lista.every((s) => !s.conferencia || s.conferencia.situacao === 'sem') && <div className="mb-4"><Aviso>Seu contador pode confirmar estes códigos aqui no Drux, sem custo. <Link className="font-semibold underline" to="/empresa#contador">Convidar o contador</Link></Aviso></div>}
      {financeiro && !consulta && <CartaoMargem mudou={carregar} />}
      {!!lista?.length && <Campo className="mb-4 w-full sm:w-96" type="search" rotulo="Buscar" placeholder={notas ? 'Nome, descrição ou código' : 'Nome ou descrição'} value={busca} onChange={(e) => setBusca(e.target.value)} />}
      {lista === null ? <p className="text-slate-500">Carregando…</p> : !lista.length ? <Vazio>Nenhum serviço cadastrado.</Vazio> : !achados.length ? <Vazio>Nenhum serviço encontrado para “{busca.trim()}”.</Vazio> : (
        <Cartao className="divide-y divide-slate-100 overflow-hidden p-0">
          {achados.map((s) => (
            <div key={s.id} className="flex items-center transition hover:bg-emerald-50/40">
              <button onClick={() => consulta && s.conferencia ? setConferindo(s) : setEditando(s)} className="flex min-w-0 flex-1 items-center gap-4 py-4 pl-5 pr-3 text-left">
                <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-slate-100 text-slate-500"><Briefcase className="h-[18px] w-[18px]" /></span>
                <div className="min-w-0 flex-1"><div className="break-words font-medium text-slate-900 sm:truncate">{s.nome}</div>{notas ? s.cod_trib_nac && <div className="text-xs text-slate-500">Código {s.cod_trib_nac}{s.cod_nbs ? ` · NBS ${s.cod_nbs}` : ''}{s.ibscbs_cst ? ' · IBS/CBS' : ''}</div> : <div className="text-xs text-slate-500 sm:truncate">{s.descricao}</div>}
                  {s.valor_padrao && <div className="numeros mt-0.5 text-sm font-semibold text-slate-700 sm:hidden">{reais(s.valor_padrao)}</div>}
                  {financeiro && s.custo != null && <div className="numeros mt-0.5 text-xs text-slate-500">Custo {reais(s.custo)}{s.valor_minimo ? ` · mínimo ${reais(s.valor_minimo)}` : ''}</div>}
                  {financeiro && !!s.valor_padrao && !!s.valor_minimo && Number(s.valor_padrao) < Number(s.valor_minimo) && <div className="mt-1 text-xs font-medium text-amber-800">Valor padrão abaixo do mínimo</div>}
                  {!!s.pendencias?.length && <div className="mt-1 inline-flex rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-600/25">Falta completar: {s.pendencias.map((p) => p.titulo).join(', ')}</div>}
                  {s.avisos_codigos?.map((a) => <div key={a} className="mt-1 text-xs font-medium text-amber-800">{a}</div>)}
                  <SeloConferencia c={s.conferencia} contador={consulta} /></div>
                <span className="numeros hidden shrink-0 text-sm font-semibold text-slate-700 sm:inline">{s.valor_padrao ? reais(s.valor_padrao) : ''}</span><ChevronRight className="hidden h-4 w-4 shrink-0 text-slate-300 sm:block" />
              </button>
              {!consulta && <Botao tipo="secundario" className="mr-4 shrink-0 px-3" onClick={() => setClonando(s)} aria-label={`Clonar ${s.nome}`}
                title="Criar outro serviço com os mesmos dados"><Copy className="h-4 w-4" /><span className="hidden sm:inline">Clonar</span></Botao>}
            </div>
          ))}
        </Cartao>
      )}
      {notas && <FontesCodigos codigos={codigos} />}
      {conferindo && <ConferirServico servico={conferindo} fechar={() => setConferindo(null)} salvo={() => { setConferindo(null); carregar() }} />}
      {editando && <FormServico inicial={editando} fechar={() => setEditando(null)} salvo={() => { if (!editando.id) setBusca(''); setEditando(null); carregar() }} />}
      {clonando && <FormServico clone inicial={copiaDe(clonando)} fechar={() => setClonando(null)} salvo={() => { setBusca(''); setClonando(null); carregar() }} />}
    </>
  )
}

// Cadastro novo com os dados de outro: sem o id, para salvar como um serviço à parte.
const copiaDe = (s: Servico): Partial<Servico> => ({ ...s, id: undefined, conferencia: null, nome: `${s.nome} (cópia)` })

function FormServico({ inicial, clone = false, fechar, salvo }: { inicial: Partial<Servico>; clone?: boolean; fechar: () => void; salvo: () => void }) {
  const { notas, financeiro, consulta } = useModulos()
  const emBranco = !inicial.id && !clone   // a cópia mantém o que veio do original, sem as sugestões de cadastro novo
  const [f, setF] = useState<Partial<Servico>>({ ...inicial, valor_padrao: formatarNumero(inicial.valor_padrao), custo: formatarNumero(inicial.custo), aliquota_iss: formatarNumero(inicial.aliquota_iss),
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
      if (!emBranco) return
      // serviço novo de empresa fora do Simples: já abre com PIS/COFINS próprios e as alíquotas sugeridas
      const [pis, cofins] = ALIQ_SUGERIDA[tipo]
      setForaSimples(true)
      setF((x) => ({ ...x, piscofins_cst: x.piscofins_cst && x.piscofins_cst !== '00' ? x.piscofins_cst : '01',
        aliq_pis: x.aliq_pis || pis, aliq_cofins: x.aliq_cofins || cofins }))
    }).catch(() => {})
  }, [emBranco])
  const [indOps, setIndOps] = useState<IndOp[]>([])
  useEffect(() => { api.get('/cindop').then(setIndOps).catch(() => {}) }, [])
  const codigos = useCodigos()
  const relacao = useRelacao(f.cod_trib_nac)
  const doNbs = relacao?.find((r) => r.nbs === f.cod_nbs)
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
  const [comIbs, setComIbs] = useState(emBranco || !!inicial.ibscbs_cst || !!inicial.pendencias?.some((p) => p.campo === 'ibscbs'))
  const semIndOp = CST_SEM_INDOP.includes(f.ibscbs_cst ?? '')
  const indOp = indOps.find((i) => i.codigo === f.ibscbs_c_ind_op)
  // Com uma só opção na tabela oficial, o Drux preenche; o que a pessoa escolheu nunca é trocado.
  const auto = useRef<Partial<Record<CodigoAuto, string>>>({})
  const [preenchidos, setPreenchidos] = useState<string[]>([])
  const preencher = (k: CodigoAuto, opcoes: string[], divergentes: string[] = []) => {
    if (f[k] && f[k] !== auto.current[k]) return        // escolhido pela pessoa
    const novo = opcoes.length === 1 && !divergentes.includes(opcoes[0]) ? opcoes[0] : ''
    auto.current[k] = novo
    if ((f[k] ?? '') !== novo) setF((x) => ({ ...x, [k]: novo, ...(k === 'ibscbs_c_class_trib' ? { ibscbs_cst: novo.slice(0, 3) } : {}) }))
  }
  useEffect(() => { if (relacao) preencher('cod_nbs', relacao.map((r) => r.nbs)) }, [relacao])
  useEffect(() => {
    if (!relacao || !comIbs) return
    preencher('ibscbs_c_class_trib', doNbs?.classes ?? [], doNbs?.divergentes)
    // a tabela só traz o indicador das operações dentro do Brasil: na exportação, a pessoa escolhe
    preencher('ibscbs_c_ind_op', Number(f.trib_issqn) === 3 ? [] : doNbs?.indops ?? [], doNbs?.divergentes)
  }, [relacao, doNbs, comIbs, f.trib_issqn])
  useEffect(() => {
    setPreenchidos((['cod_nbs', 'ibscbs_c_class_trib', 'ibscbs_c_ind_op'] as const).filter((k) => f[k] && f[k] === auto.current[k]))
  }, [f])
  const escolher = (k: 'cod_trib_nac' | CodigoAuto) => (v: string) => {
    if (k !== 'cod_trib_nac') auto.current[k] = undefined
    setF((x) => ({ ...x, [k]: v, ...(k === 'ibscbs_c_class_trib' ? { ibscbs_cst: v.slice(0, 3) } : {}) }))
  }
  const ajudaCodigo = (k: CodigoAuto, indicados?: string[]) => {
    const v = f[k]
    if (v && preenchidos.includes(k)) return 'Preenchido pela tabela oficial. Confirme com seu contador.'
    if (!indicados?.length) return undefined
    if (v && doNbs?.divergentes.includes(v)) return 'O Portal Nacional e a Receita não concordam sobre este código. Confirme com seu contador.'
    if (v) return indicados.includes(v) ? undefined : 'Fora da tabela oficial para este serviço. Pode estar certo, mas confirme com seu contador.'
    return indicados.length === 1 ? 'Há uma opção na tabela oficial, mas as fontes não concordam. Confirme com seu contador.'
      : `${indicados.length} opções na tabela oficial para este serviço.`
  }
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  const set = (k: keyof Servico) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value })

  async function salvar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setCarregando(true)
    const { id, conferencia: _c, ...d } = f
    void _c
    const dados = {
      ...d, valor_padrao: paraNumero(d.valor_padrao), custo: paraNumero(d.custo), aliquota_iss: paraNumero(d.aliquota_iss),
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
    <Janela titulo={consulta ? 'Serviço' : f.id ? 'Editar serviço' : clone ? 'Clonar serviço' : 'Novo serviço'} aberta fechar={fechar}>
      <form onSubmit={salvar}><fieldset disabled={consulta} className="grid gap-4 sm:grid-cols-6">
        {inicial.conferencia?.situacao === 'corrigir' && <div className="sm:col-span-6"><Aviso tipo="atencao"><b>O contador pediu correção:</b> {inicial.conferencia.observacao}</Aviso></div>}
        {inicial.conferencia?.situacao === 'conferido' && <div className="sm:col-span-6"><Aviso>O contador conferiu estes dados. Se você mudar a descrição ou um código, ele precisará conferir de novo.</Aviso></div>}
        {clone && <div className="space-y-3 sm:col-span-6">
          <Aviso>Todos os dados foram copiados. Mude o nome e a descrição e salve. O serviço original não é alterado.</Aviso>
          {!!inicial.avisos_codigos?.length && <Aviso tipo="atencao">{inicial.avisos_codigos.join(' ')} Confirme com seu contador antes de salvar a cópia.</Aviso>}
        </div>}
        <Campo className="sm:col-span-4" rotulo="Nome curto (só para você)" placeholder="Ex.: Consultoria mensal" required value={f.nome ?? ''} onChange={set('nome')} />
        <CampoNumero className="sm:col-span-2" rotulo="Valor padrão" unidade="R$" valor={f.valor_padrao ?? ''} mudar={(v) => setF({ ...f, valor_padrao: v })} />
        {financeiro && <>
        <CampoNumero className="sm:col-span-2" rotulo="Custo por venda" unidade="R$" valor={f.custo ?? ''} mudar={(v) => setF((x) => ({ ...x, custo: v }))} />
        <p className="self-center text-xs text-slate-500 sm:col-span-4">Quanto você paga por este serviço em cada venda. {notas && 'Não vai na nota. '}As vendas dele que estão sem custo recebem este valor.</p>
        <div className="empty:hidden sm:col-span-6"><PreviaMargem custo={f.custo} valor={f.valor_padrao} /></div>
        </>}
        <label className="block sm:col-span-6">
          <Rotulo texto={notas ? 'Descrição que vai na nota' : 'Descrição'} obrigatorio />
          <textarea rows={2} required autoFocus={clone} value={f.descricao ?? ''} onChange={set('descricao')} className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
        </label>
        {notas && <>
        <div className="sm:col-span-6"><Aviso>Os códigos fiscais abaixo devem ser confirmados com o seu contador. Eles definem como o serviço é tributado.</Aviso></div>
        <BuscaCodigo className="sm:col-span-6" rotulo="Código de tributação nacional" obrigatorio tamanho={6} valor={f.cod_trib_nac ?? ''} mudar={escolher('cod_trib_nac')}
          lista={codigos?.servicos} dica="Digite o código ou parte do nome. Ex.: 010302 ou contabilidade" ajuda="Item da LC 116 em 6 dígitos (item, subitem e desdobro)." />
        <BuscaCodigo className="sm:col-span-6" rotulo="Código NBS" obrigatorio={comIbs} tamanho={9} valor={f.cod_nbs ?? ''} mudar={escolher('cod_nbs')}
          lista={codigos?.nbs} indicados={relacao?.map((r) => r.nbs)} dica="Escolha na lista ou digite. Ex.: 115090000" ajuda={ajudaCodigo('cod_nbs', relacao?.map((r) => r.nbs))} />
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
            <BuscaCodigo className="sm:col-span-6" rotulo="Classificação tributária (cClassTrib)" obrigatorio tamanho={6} valor={f.ibscbs_c_class_trib ?? ''} mudar={escolher('ibscbs_c_class_trib')}
              lista={codigos?.classes} indicados={doNbs?.classes} divergentes={doNbs?.divergentes} dica="Escolha na lista ou digite. Ex.: 000001"
              ajuda={ajudaCodigo('ibscbs_c_class_trib', doNbs?.classes)} />
            {f.ibscbs_cst && <p className="-mt-2 text-xs text-slate-500 sm:col-span-6">CST {f.ibscbs_cst}, preenchido a partir da classificação (são os 3 primeiros dígitos).</p>}
            {/^[25]/.test(f.ibscbs_cst ?? '') && (
              <div className="sm:col-span-6"><Aviso tipo="atencao">Esta classificação é um tratamento especial (como alíquota reduzida ou suspensão) e só vale para quem cumpre as condições da LC 214/2025. Confirme com seu contador; se a empresa não cumpre, o comum é a tributação integral (000001).</Aviso></div>
            )}
            {semIndOp ? <p className="text-xs text-slate-500 sm:col-span-6">Com este CST não há tributação de IBS/CBS, e o indicador de operação (cIndOp) não vai na nota.</p> : (
              <BuscaCodigo className="sm:col-span-6" rotulo="Indicador de operação (cIndOp)" obrigatorio tamanho={6} valor={f.ibscbs_c_ind_op ?? ''} mudar={escolher('ibscbs_c_ind_op')}
                lista={indOps.map((i) => [i.codigo, `${i.tipo} (${i.incidencia})`])} indicados={doNbs?.indops} divergentes={doNbs?.divergentes} dica="Escolha na lista"
                ajuda={Number(f.trib_issqn) === 3 ? 'A tabela traz os casos dentro do Brasil. Na exportação, confirme o indicador com seu contador.' : ajudaCodigo('ibscbs_c_ind_op', doNbs?.indops)} />
            )}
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
        </>}
        {notas && <div className="sm:col-span-6"><LegendaObrigatorio /></div>}
        <div className="sm:col-span-6"><Erros lista={erros} /></div>
        {!consulta && <div className="flex justify-between border-t border-slate-100 pt-4 sm:col-span-6">
          {f.id ? <Botao type="button" tipo="perigo" onClick={async () => { await api.del(`/servicos/${f.id}`); salvo() }}>Remover</Botao> : <span />}
          <Botao carregando={carregando}>Salvar</Botao>
        </div>}
      </fieldset></form>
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
