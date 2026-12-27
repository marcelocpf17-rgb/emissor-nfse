import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { combina } from '../busca'
import { baixarArquivo, api, data, documento, ErroApi, formatarNumero, hoje, paraNumero, reais, textoErro, type Cliente, type Nota, type Pendencia, type Servico, type Venda } from '../api'
import { ChevronDown, ClipboardCheck } from 'lucide-react'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Passo, PendenciasFiscais, Situacao, Titulo, Vazio } from '../ui'
import { CampoCidade } from '../cidade'
import { InfoAliquotaIss, issPelaCidade, useAliquotaIss } from '../iss'

// Competência a partir da qual ME/EPP do Simples emite pelo Emissor Nacional, mesmo em cidade com sistema próprio
// https://www.gov.br/nfse/pt-br/noticias/nfs-e-informa-diretrizes-sobre-a-obrigatoriedade-da-emissao-da-nfs-e-nacional-para-optantes-do-simples-nacional
const SIMPLES_NO_NACIONAL = '2026-11-01'
const novaChave = () => `tela-${Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, '0')).join('')}`

type Previa = {
  ok: boolean; mensagens: string[]; numero_dps?: number; ambiente?: string; tomador?: string; servico?: string
  descricao?: string; valor?: string; iss_retido?: boolean; com_ibscbs?: boolean; tem_certificado?: boolean
  tp_ret_issqn?: number; aliquota_iss?: string | null; total_retido_federal?: string; valor_liquido?: string
  descontos?: string; local_prestacao?: string; info_compl?: string | null; pendencias?: Pendencia[]
}

type Extras = {
  desc_incond: string; desc_cond: string; info_compl: string; local: 'empresa' | 'municipio' | 'exterior'
  cod_municipio_prest: string; cod_pais_prest: string
  md_prestacao: string; vinc_prest: string; tp_moeda: string; v_serv_moeda: string; n_fatura: string; n_cont_cambio: string; mdic: string
  tp_imunidade: string; exig_susp_tipo: string; exig_susp_processo: string
  bm_numero: string; bm_tipo: 'p' | 'v'; bm_red: string
  ajuste_tipo: 'p' | 'v'; ajuste: string; interm_cliente_id: string
  obra_tipo: 'cno' | 'cib'; obra_codigo: string; obra_insc_imob: string
  ev_nome: string; ev_dt_ini: string; ev_dt_fim: string; ev_id: string; ev_cep: string; ev_logradouro: string; ev_numero: string; ev_bairro: string
}
// Regra E0455 do portal: ME/EPP no Simples só deduz a base do ISS nestes códigos de serviço
const OBRA_PERMITIDA = new Set('070201 070202 070401 070501 070502 070601 070602 070701 070801 071701 071901 141403 141404'.split(' '))
const AJUSTE_BC_SIMPLES = new Set(`042201 042301 050901 060101 060201 070201 070202 070501 070502 090201 090202 100101
100102 100103 100104 100105 100201 100202 100301 100401 100402 100403 100501 100502 100601 100701 100801 100901
101001 150101 150102 150103 150104 150105 151001 151002 151003 151004 151005 160201 170501 170601 171001 171002
171101 171102 171201 210101 250301`.split(/\s+/))
const IMUNIDADES: [string, string][] = [
  ['', 'Escolha o tipo'], ['1', 'Patrimônio, renda ou serviços dos entes públicos (CF art. 150, VI, a)'],
  ['2', 'Templos de qualquer culto (VI, b)'], ['3', 'Partidos, sindicatos, educação e assistência social sem fins lucrativos (VI, c)'],
  ['4', 'Livros, jornais e periódicos (VI, d)'], ['5', 'Fonogramas e videofonogramas musicais brasileiros (VI, e)'], ['0', 'Imunidade (tipo não informado)'],
]
const EXTRAS_VAZIO: Extras = {
  desc_incond: '', desc_cond: '', info_compl: '', local: 'empresa', cod_municipio_prest: '', cod_pais_prest: '',
  md_prestacao: '1', vinc_prest: '0', tp_moeda: '220', v_serv_moeda: '', n_fatura: '', n_cont_cambio: '', mdic: '0',
  tp_imunidade: '', exig_susp_tipo: '', exig_susp_processo: '', bm_numero: '', bm_tipo: 'p', bm_red: '',
  ajuste_tipo: 'p', ajuste: '', interm_cliente_id: '', obra_tipo: 'cno', obra_codigo: '', obra_insc_imob: '',
  ev_nome: '', ev_dt_ini: '', ev_dt_fim: '', ev_id: '', ev_cep: '', ev_logradouro: '', ev_numero: '', ev_bairro: '',
}

// Retenções federais: o usuário informa o percentual e o Drux calcula o valor retido.
const FEDERAIS: [chave: 'irrf' | 'cp' | 'csll' | 'pis' | 'cofins', rotulo: string, comum: string][] = [
  ['irrf', 'IRRF', 'comum: 1,5% ou 1%'], ['cp', 'INSS (contribuição previdenciária)', 'comum: 11% (cessão de mão de obra)'],
  ['csll', 'CSLL', 'comum: 1%'], ['pis', 'PIS', 'comum: 0,65%'], ['cofins', 'COFINS', 'comum: 3%'],
]
type Pcts = Record<'irrf' | 'cp' | 'csll' | 'pis' | 'cofins', string>
const PCTS_VAZIO: Pcts = { irrf: '', cp: '', csll: '', pis: '', cofins: '' }
const TP_RET_ISS: Record<number, string> = { 1: 'Não retido', 2: 'Retido pelo cliente (tomador)', 3: 'Retido pelo intermediário' }

export default function Emitir() {
  const [params] = useSearchParams()
  const [clientes, setClientes] = useState<Cliente[]>([])
  const [servicos, setServicos] = useState<Servico[]>([])
  const [busca, setBusca] = useState('')
  const [buscaServico, setBuscaServico] = useState('')
  const [clienteId, setClienteId] = useState<number | null>(null)
  const [servicoId, setServicoId] = useState<number | null>(null)
  const [valor, setValor] = useState('')
  const [descricao, setDescricao] = useState('')
  const [competencia, setCompetencia] = useState(hoje)
  const [chavePedido, setChavePedido] = useState('')   // a mesma revisão nunca vira duas notas
  const [venda, setVenda] = useState<Venda | null>(null)   // nota de uma venda: os dados vêm dela
  const [previa, setPrevia] = useState<Previa | null>(null)
  const [ciente, setCiente] = useState(false)   // confirmou que quer emitir com informação fiscal faltando
  const [nota, setNota] = useState<Nota | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  const [tpRetIss, setTpRetIss] = useState('')          // '' = conforme cadastro do serviço/cliente
  const [aliqIss, setAliqIss] = useState<string | null>(null)   // null = não mexeu: vale a sugerida
  const [issCidade, setIssCidade] = useState(false)
  const [comFederais, setComFederais] = useState(false)
  const [pcts, setPcts] = useState<Pcts>(PCTS_VAZIO)
  const [simples, setSimples] = useState(false)
  const [meEpp, setMeEpp] = useState(false)
  const [ex, setEx] = useState<Extras>(EXTRAS_VAZIO)
  const [maisOpcoes, setMaisOpcoes] = useState(false)
  const mudaEx = (k: keyof Extras, v: string) => { setEx((x) => ({ ...x, [k]: v })); setPrevia(null) }

  useEffect(() => {
    api.get('/empresa').then((e) => { setSimples(Number(e?.op_simples) !== 1); setMeEpp(Number(e?.op_simples) === 3); setIssCidade(issPelaCidade(e)) }).catch(() => {})
    Promise.all([api.get('/clientes'), api.get('/servicos')]).then(async ([c, s]) => {
      setClientes(c)
      setServicos(s)
      const daVenda = params.get('venda')
      if (daVenda) {
        const v: Venda = await api.get(`/vendas/${daVenda}`)
        setVenda(v); setClienteId(v.cliente_id); setServicoId(v.servico_id); setValor(formatarNumero(v.valor)); setDescricao(v.descricao)
        setCompetencia(v.prestado_em ?? hoje())
      }
      const de = params.get('de')   // "emitir igual" a partir de uma nota anterior
      if (de) {
        const n: Nota = await api.get(`/notas/${de}`)
        setClienteId(n.cliente_id); setServicoId(n.servico_id); setValor(formatarNumero(n.valor)); setDescricao(n.descricao)
        const r = n.retencoes ?? {}
        if (r.tp_ret_issqn) setTpRetIss(String(r.tp_ret_issqn))
        if (r.aliquota_iss) setAliqIss(formatarNumero(r.aliquota_iss))
        const v = paraNumero(formatarNumero(n.valor))
        const novo = { ...PCTS_VAZIO }
        for (const [k] of FEDERAIS) if (r[k] && Number(v)) novo[k] = formatarNumero(String((Number(r[k]) / Number(v)) * 100))
        if (Object.values(novo).some(Boolean)) { setPcts(novo); setComFederais(true) }
        const x = (n.extras ?? {}) as Record<string, string> & { comext?: Record<string, string>; evento?: Record<string, string> }
        if (Object.keys(x).length) {
          setEx({ ...EXTRAS_VAZIO, ...x, ...(x.comext ?? {}),
            desc_incond: x.desc_incond ? formatarNumero(x.desc_incond) : '', desc_cond: x.desc_cond ? formatarNumero(x.desc_cond) : '',
            v_serv_moeda: (x.comext?.v_fatura || x.comext?.v_serv_moeda) ? formatarNumero(x.comext.v_fatura || x.comext.v_serv_moeda) : '', n_fatura: x.comext?.n_fatura ?? '', n_cont_cambio: x.comext?.n_cont_cambio ?? '',
            ...(x.bm_p_red || x.bm_v_red ? { bm_tipo: x.bm_v_red ? 'v' : 'p', bm_red: formatarNumero(x.bm_v_red || x.bm_p_red) } : {}),
            ...(x.ajuste_bc_p || x.ajuste_bc_v ? { ajuste_tipo: x.ajuste_bc_v ? 'v' : 'p', ajuste: formatarNumero(x.ajuste_bc_v || x.ajuste_bc_p) } : {}),
            ...(x.obra_cno || x.obra_cib ? { obra_tipo: x.obra_cib ? 'cib' : 'cno', obra_codigo: x.obra_cib || x.obra_cno } : {}),
            ...(x.evento ? { ev_nome: x.evento.nome ?? '', ev_dt_ini: x.evento.dt_ini ?? '', ev_dt_fim: x.evento.dt_fim ?? '', ev_id: x.evento.id_evento ?? '',
              ev_cep: x.evento.cep ?? '', ev_logradouro: x.evento.logradouro ?? '', ev_numero: x.evento.numero ?? '', ev_bairro: x.evento.bairro ?? '' } : {}),
          } as Extras)
          setMaisOpcoes(true)
        }
      }
    }).catch(() => {})
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const cliente = clientes.find((c) => c.id === clienteId)
  const exportacao = Number(servicos.find((s) => s.id === servicoId)?.trib_issqn) === 3
  const imune = Number(servicos.find((s) => s.id === servicoId)?.trib_issqn) === 2
  const codServico = servicos.find((s) => s.id === servicoId)?.cod_trib_nac ?? ''
  const deducaoPermitida = !meEpp || AJUSTE_BC_SIMPLES.has(codServico)
  const obraPermitida = OBRA_PERMITIDA.has(codServico)                      // regra E0372
  const eventoPermitido = codServico !== '990101' && (codServico.startsWith('12') || codServico.startsWith('1710'))   // regra E0392
  const clienteCpf = (cliente?.documento ?? '').length === 11              // regra E0655
  const servico = servicos.find((s) => s.id === servicoId)
  // escolhida na nota; senão a do cadastro do serviço; senão a do cliente que retém o ISS
  const retencaoCadastro = Number(servico?.tp_ret_issqn ?? 1) !== 1 ? Number(servico?.tp_ret_issqn) : cliente?.retem_iss ? 2 : 1
  const retencaoIss = Number(tpRetIss) || retencaoCadastro
  const consultaIss = useAliquotaIss(!servico || !clienteId || (ex.local === 'municipio' && !ex.cod_municipio_prest) ? null : {
    cod_trib_nac: servico.cod_trib_nac, trib_issqn: servico.trib_issqn, cliente_id: clienteId, local: ex.local,
    tp_ret_issqn: retencaoIss, retencao_da_nota: 1,
    cod_municipio_prest: ex.local === 'municipio' ? ex.cod_municipio_prest : null })
  const iss = consultaIss.iss
  const tributavel = Number(servico?.trib_issqn ?? 1) === 1
  const mostraAliqIss = !!servico && !!cliente && tributavel && (issCidade || retencaoIss !== 1)
  const aliqDoPortal = issCidade && !!iss && !iss.editavel
  // presumido/real: a do cadastro vale na cidade da empresa; em outra cidade, a de lá
  const aliqSugerida = !issCidade || !iss ? '' : aliqDoPortal ? formatarNumero(iss.aliquota)
    : formatarNumero((iss.na_cidade_da_empresa && servico?.aliquota_iss) || iss.aliquota)
  const filtrados = useMemo(() => clientes.filter((c) => combina(busca, [c.nome], [c.documento, c.nif])), [clientes, busca])
  // o serviço já escolhido continua à vista, mesmo fora da pesquisa
  const servicosAchados = servicos.filter((s) => s.id === servicoId || combina(buscaServico, [s.nome, s.descricao], [s.cod_trib_nac, s.cod_nbs]))

  function escolherServico(s: Servico) {
    setServicoId(s.id)
    setDescricao(s.descricao)
    if (s.valor_padrao && !valor) setValor(formatarNumero(s.valor_padrao))
    setAliqIss(null)
    if ([2, 3].includes(Number(s.trib_issqn))) setMaisOpcoes(true)   // imunidade/exportação pedem dados extras
    setPrevia(null)
  }

  const valorRetido = (k: keyof Pcts) => {
    const v = Number(paraNumero(valor)) || 0, p = Number(paraNumero(pcts[k])) || 0
    return p > 0 ? (Math.round(v * p) / 100).toFixed(2) : null
  }
  const retencoes = () => {
    const r: Record<string, string | number | null> = {}
    if (tpRetIss) r.tp_ret_issqn = Number(tpRetIss)
    if (mostraAliqIss && !aliqDoPortal && aliqIss) r.aliquota_iss = paraNumero(aliqIss)
    if (comFederais) for (const [k] of FEDERAIS) r[k] = valorRetido(k)
    return r
  }
  const extras = () => ({
    desc_incond: ex.desc_incond ? paraNumero(ex.desc_incond) : null, desc_cond: ex.desc_cond ? paraNumero(ex.desc_cond) : null,
    info_compl: ex.info_compl || null, local: ex.local,
    cod_municipio_prest: ex.local === 'municipio' ? ex.cod_municipio_prest : null,
    cod_pais_prest: ex.local === 'exterior' ? ex.cod_pais_prest : null,
    comext: ex.local === 'exterior' || exportacao ? {
      md_prestacao: Number(ex.md_prestacao), vinc_prest: Number(ex.vinc_prest), tp_moeda: ex.tp_moeda,
      v_fatura: ex.v_serv_moeda ? paraNumero(ex.v_serv_moeda) : null, n_fatura: ex.n_fatura || null, n_cont_cambio: ex.n_cont_cambio || null, mdic: Number(ex.mdic) } : null,
    tp_imunidade: imune && ex.tp_imunidade !== '' ? Number(ex.tp_imunidade) : null,
    exig_susp_tipo: ex.exig_susp_tipo ? Number(ex.exig_susp_tipo) : null,
    exig_susp_processo: ex.exig_susp_tipo ? ex.exig_susp_processo : null,
    bm_numero: ex.bm_numero || null,
    bm_p_red: ex.bm_numero && ex.bm_tipo === 'p' && ex.bm_red ? paraNumero(ex.bm_red) : null,
    bm_v_red: ex.bm_numero && ex.bm_tipo === 'v' && ex.bm_red ? paraNumero(ex.bm_red) : null,
    ajuste_bc_p: deducaoPermitida && ex.ajuste_tipo === 'p' && ex.ajuste ? paraNumero(ex.ajuste) : null,
    ajuste_bc_v: deducaoPermitida && ex.ajuste_tipo === 'v' && ex.ajuste ? paraNumero(ex.ajuste) : null,
    interm_cliente_id: ex.interm_cliente_id ? Number(ex.interm_cliente_id) : null,
    obra_cno: ex.obra_tipo === 'cno' && ex.obra_codigo ? ex.obra_codigo : null,
    obra_cib: ex.obra_tipo === 'cib' && ex.obra_codigo ? ex.obra_codigo : null,
    obra_insc_imob: ex.obra_insc_imob || null,
    evento: ex.ev_nome ? { nome: ex.ev_nome, dt_ini: ex.ev_dt_ini || null, dt_fim: ex.ev_dt_fim || null, id_evento: ex.ev_id || null,
      cep: ex.ev_cep || null, logradouro: ex.ev_logradouro || null, numero: ex.ev_numero || null, bairro: ex.ev_bairro || null } : null,
  })
  const corpo = () => ({ cliente_id: clienteId, servico_id: servicoId, valor: paraNumero(valor), descricao, competencia: competencia || null, venda_id: venda?.id ?? null,
    retencoes: retencoes(), extras: extras() })

  async function revisar() {
    setErros([]); setCarregando(true)
    try { setCiente(false); setPrevia(await api.post('/notas/previa', corpo())); setChavePedido(novaChave()) }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }

  const [enviando, setEnviando] = useState(false)
  async function emitir() {
    setErros([]); setCarregando(true); setEnviando(true)
    try { setNota(await api.post('/notas', { ...corpo(), ciente_pendencias: ciente, chave_pedido: chavePedido })) }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false); setEnviando(false) }
  }

  function recomecar() {
    setNota(null); setVenda(null); setPrevia(null); setClienteId(null); setServicoId(null); setValor(''); setDescricao(''); setCompetencia(hoje()); setBusca(''); setBuscaServico('')
    setTpRetIss(''); setAliqIss(null); setComFederais(false); setPcts(PCTS_VAZIO); setEx(EXTRAS_VAZIO); setMaisOpcoes(false)
  }

  const pend = previa?.pendencias ?? []
  const falta = pend.some((x) => x.nivel === 'obrigatoria') || (pend.length > 0 && !ciente)

  if (nota) return <Resultado nota={nota} recomecar={recomecar} />
  if (enviando && previa) {
    return (
      <>
        <Titulo>Enviando a nota ao portal</Titulo>
        <Cartao className="space-y-4">
          <div className="flex items-center gap-3">
            <Situacao s="enviando" />
            <span className="h-4 w-4 animate-spin rounded-full border-2 border-emerald-600 border-t-transparent" aria-hidden />
          </div>
          <p className="text-sm text-slate-600">{previa.tomador} · {reais(previa.valor)}</p>
          <p className="text-sm text-slate-500">Aguarde: a situação muda sozinha aqui assim que o portal responder (normalmente em poucos segundos). Não feche esta página.</p>
        </Cartao>
      </>
    )
  }

  if (!servicos.length || !clientes.length) {
    return (
      <>
        <Titulo>Emitir nota</Titulo>
        <Vazio>
          Antes da primeira nota, cadastre {!clientes.length && <Link className="text-emerald-700 underline" to="/clientes">um cliente</Link>}
          {!clientes.length && !servicos.length && ' e '}
          {!servicos.length && <Link className="text-emerald-700 underline" to="/servicos">um serviço</Link>}.
          É só uma vez: depois a emissão leva poucos cliques.
        </Vazio>
      </>
    )
  }

  return (
    <>
      <Titulo sub="Cliente, serviço, valor e retenções.">Emitir nota</Titulo>
      <div className="space-y-4">
        {venda && (
          <Aviso>Nota da venda{venda.numero_pedido ? ` do pedido ${venda.numero_pedido}` : ''} para {venda.cliente}. Para mudar cliente, serviço, valor ou data, altere em{' '}
            <Link className="underline" to="/vendas">Vendas</Link>.</Aviso>
        )}
        <Cartao>
          <Passo n={1} titulo="Para quem é a nota?" feito={!!cliente} />
          {cliente ? (
            <div className="flex items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50/60 px-4 py-3.5">
              <div><div className="font-medium">{cliente.nome}</div><div className="text-xs text-slate-600">{documento(cliente.documento) || cliente.nif}</div></div>
              <button className="rounded-lg px-3 py-1.5 text-sm font-semibold text-emerald-700 transition hover:bg-emerald-100" onClick={() => { setClienteId(null); setPrevia(null) }}>Trocar</button>
            </div>
          ) : (
            <>
              <Campo rotulo="Buscar cliente" placeholder="Nome ou CPF/CNPJ" value={busca} onChange={(e) => setBusca(e.target.value)} />
              <div className="mt-2 max-h-60 divide-y divide-slate-100 overflow-y-auto rounded-xl border border-slate-200">
                {filtrados.map((c) => (
                  <button key={c.id} onClick={() => { setClienteId(c.id); setPrevia(null) }} className="block w-full px-4 py-2.5 text-left transition hover:bg-emerald-50/50">
                    <div className="text-sm font-medium">{c.nome}</div>
                    <div className="text-xs text-slate-500">{documento(c.documento) || c.nif}</div>
                  </button>
                ))}
                {!filtrados.length && <div className="px-4 py-3 text-sm text-slate-500">Nenhum cliente encontrado. <Link to="/clientes" className="text-emerald-700 underline">Cadastrar novo</Link></div>}
              </div>
            </>
          )}
        </Cartao>

        <Cartao>
          <Passo n={2} titulo="Qual serviço?" feito={!!servicoId} />
          <Campo type="search" rotulo="Buscar serviço" placeholder="Nome, descrição ou código" value={buscaServico} onChange={(e) => setBuscaServico(e.target.value)} />
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {servicosAchados.map((s) => (
              <button key={s.id} onClick={() => escolherServico(s)}
                className={`rounded-xl border px-4 py-3.5 text-left transition ${s.id === servicoId ? 'border-emerald-500 bg-emerald-50/60 ring-4 ring-emerald-50' : 'border-slate-200 hover:border-slate-300 hover:bg-slate-50'}`}>
                <div className="text-sm font-medium">{s.nome}</div>
                <div className="text-xs text-slate-500">Código {s.cod_trib_nac}{s.valor_padrao ? ` · ${reais(s.valor_padrao)}` : ''}</div>
              </button>
            ))}
          </div>
          {!servicosAchados.length && <p className="px-1 text-sm text-slate-500">Nenhum serviço encontrado. <Link to="/servicos" className="text-emerald-700 underline">Cadastrar novo</Link></p>}
        </Cartao>

        <Cartao>
          <Passo n={3} titulo="Valor e descrição" feito={!!valor && !!descricao.trim()} />
          <div className="grid gap-4 sm:grid-cols-3">
            <CampoNumero rotulo="Valor" unidade="R$" valor={valor} mudar={(v) => { setValor(v); setPrevia(null) }} />
            <label className="block sm:col-span-2">
              <span className="mb-1.5 block text-[0.8rem] font-medium text-slate-600">Descrição que vai na nota</span>
              <textarea rows={3} value={descricao} onChange={(e) => { setDescricao(e.target.value); setPrevia(null) }}
                className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
            </label>
            <Campo rotulo="Data do serviço (competência)" type="date" required max={hoje()} value={competencia}
              onChange={(e) => { setCompetencia(e.target.value); setPrevia(null) }} />
          </div>
          {meEpp && !!competencia && competencia < SIMPLES_NO_NACIONAL && (
            <div className="mt-4"><Aviso tipo="atencao">Empresa do Simples passou a emitir pelo portal nacional para serviços a partir de 01/11/2026. Em cidade com sistema próprio, como Brasília, a nota de serviço anterior a essa data sai pelo sistema da prefeitura. Confirme com seu contador antes de emitir aqui.</Aviso></div>
          )}
        </Cartao>

        <Cartao>
          <Passo n={4} titulo="Retenções" sub="Impostos que o cliente desconta do pagamento e recolhe no lugar da sua empresa." />
          <div className="grid gap-4 sm:grid-cols-3">
            <Escolha className="sm:col-span-2" rotulo="ISS" value={tpRetIss} onChange={(e) => { setTpRetIss(e.target.value); setPrevia(null) }}
              opcoes={[['', 'Conforme o cadastro do serviço e do cliente'], [1, TP_RET_ISS[1]], ...(clienteCpf ? [] : [[2, TP_RET_ISS[2]] as [number, string]]), [3, TP_RET_ISS[3]]]} />
            {mostraAliqIss && (
              <CampoNumero rotulo={issCidade ? 'Alíquota do ISS' : 'Alíquota efetiva do ISS'} unidade="%" obrigatorio readOnly={aliqDoPortal}
                ajuda={aliqDoPortal ? 'Definida pela cidade no portal.' : issCidade ? undefined : 'Do Simples, no mês anterior.'}
                valor={aliqDoPortal ? aliqSugerida : aliqIss ?? aliqSugerida} mudar={(v) => { if (!aliqDoPortal && v !== (aliqIss ?? aliqSugerida)) { setAliqIss(v); setPrevia(null) } }} />
            )}
          </div>
          <InfoAliquotaIss className="mt-4" {...consultaIss} />
          {clienteCpf && <p className="mt-2 text-xs text-slate-500">Cliente pessoa física (CPF): pela regra do portal (E0655), o ISS não pode ser retido por ele.</p>}
          <label className="mt-4 flex cursor-pointer items-center gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm transition hover:bg-slate-50">
            <input type="checkbox" className="h-4 w-4 accent-emerald-600" checked={comFederais} onChange={(e) => { setComFederais(e.target.checked); setPrevia(null) }} />
            Esta nota tem retenção de tributos federais (IRRF, INSS, CSLL, PIS ou COFINS)
          </label>
          {comFederais && (
            <div className="mt-3 space-y-3">
              {simples && <Aviso tipo="atencao">Em regra, empresas do Simples Nacional não sofrem retenção de IRRF, CSLL, PIS e COFINS. A retenção de INSS pode acontecer em cessão de mão de obra. Confirme com seu contador antes de emitir.</Aviso>}
              <div className="grid gap-3 sm:grid-cols-5">
                {FEDERAIS.map(([k, rot, comum]) => (
                  <div key={k}>
                    <CampoNumero rotulo={rot} unidade="%" valor={pcts[k]} mudar={(v) => { setPcts({ ...pcts, [k]: v }); setPrevia(null) }} ajuda={comum} />
                    {valorRetido(k) && <p className="mt-1 text-xs font-medium text-slate-700">Retido: {reais(valorRetido(k)!)}</p>}
                  </div>
                ))}
              </div>
              <p className="text-xs text-slate-500">Os percentuais sugeridos são só referência: um contador habilitado deve confirmar quais retenções se aplicam.</p>
            </div>
          )}
        </Cartao>

        <Cartao>
          <button type="button" className="flex w-full items-center justify-between text-left" onClick={() => setMaisOpcoes(!maisOpcoes)}>
            <Passo n={5} titulo={<>Mais opções <span className="text-sm font-normal text-slate-400">(opcional)</span></>}
              sub="Descontos, local, informações complementares, dedução, situação especial do ISS, intermediário, obra e evento."
              extra={<span className="inline-flex shrink-0 items-center gap-1 rounded-lg px-2 py-1 text-sm font-semibold text-emerald-700">{maisOpcoes ? 'Esconder' : 'Mostrar'}<ChevronDown className={`h-4 w-4 transition ${maisOpcoes ? 'rotate-180' : ''}`} /></span>} />
          </button>
          {maisOpcoes && (
            <div className="mt-4 grid gap-4 sm:grid-cols-6">
              <CampoNumero className="sm:col-span-3" rotulo="Desconto incondicionado" unidade="R$" valor={ex.desc_incond} mudar={(v) => mudaEx('desc_incond', v)}
                ajuda="Dado na hora, sem depender de nada. Reduz a base do ISS." />
              <CampoNumero className="sm:col-span-3" rotulo="Desconto condicionado" unidade="R$" valor={ex.desc_cond} mudar={(v) => mudaEx('desc_cond', v)}
                ajuda="Depende de condição (ex.: pagar até o vencimento). Não reduz a base do ISS." />
              <Escolha className="sm:col-span-3" rotulo="Onde o serviço foi prestado?" value={ex.local} onChange={(e) => mudaEx('local', e.target.value)}
                opcoes={[['empresa', 'Na cidade da minha empresa'], ['municipio', 'Em outra cidade do Brasil'], ['exterior', 'No exterior']]} />
              {ex.local === 'municipio' && (
                <CampoCidade className="sm:col-span-3" rotulo="Cidade onde o serviço foi prestado" obrigatorio codigo={ex.cod_municipio_prest}
                  mudar={(cod) => mudaEx('cod_municipio_prest', cod)} />
              )}
              {ex.local === 'exterior' && (
                <Campo className="sm:col-span-3" rotulo="País (sigla de 2 letras)" obrigatorio maxLength={2} placeholder="US" value={ex.cod_pais_prest}
                  onChange={(e) => mudaEx('cod_pais_prest', e.target.value.toUpperCase())} />
              )}
              {(ex.local === 'exterior' || exportacao) && (
                <div className="grid gap-4 rounded-lg border border-slate-200 bg-slate-50 p-4 sm:col-span-6 sm:grid-cols-6">
                  <p className="text-sm font-medium sm:col-span-6">Comércio exterior</p>
                  <Escolha className="sm:col-span-3" rotulo="Modo de prestação" obrigatorio value={ex.md_prestacao} onChange={(e) => mudaEx('md_prestacao', e.target.value)}
                    opcoes={[['1', 'Transfronteiriço (feito daqui para lá)'], ['2', 'Consumo no Brasil (cliente veio ao Brasil)'], ['3', 'Presença comercial no exterior'], ['4', 'Movimento temporário de pessoas']]} />
                  <Escolha className="sm:col-span-3" rotulo="Vínculo com o cliente" value={ex.vinc_prest} onChange={(e) => mudaEx('vinc_prest', e.target.value)}
                    opcoes={[['0', 'Sem vínculo'], ['1', 'Controlada'], ['2', 'Controladora'], ['3', 'Coligada'], ['4', 'Matriz'], ['5', 'Filial ou sucursal'], ['6', 'Outro vínculo']]} />
                  <Escolha className="sm:col-span-2" rotulo="Moeda" obrigatorio value={['220', '978'].includes(ex.tp_moeda) ? ex.tp_moeda : 'outra'}
                    onChange={(e) => mudaEx('tp_moeda', e.target.value === 'outra' ? '' : e.target.value)}
                    opcoes={[['220', 'Dólar americano'], ['978', 'Euro'], ['outra', 'Outra (código do Banco Central)']]} />
                  {!['220', '978'].includes(ex.tp_moeda) && (
                    <Campo className="sm:col-span-2" rotulo="Código da moeda (BACEN)" obrigatorio maxLength={3} value={ex.tp_moeda}
                      onChange={(e) => mudaEx('tp_moeda', e.target.value.replace(/\D/g, ''))} />
                  )}
                  <Campo className="sm:col-span-2" rotulo="Nº da fatura" inputMode="numeric" maxLength={20} value={ex.n_fatura} ajuda="Opcional. Só números."
                    onChange={(e) => mudaEx('n_fatura', e.target.value.replace(/\D/g, ''))} />
                  <Campo className="sm:col-span-2" rotulo="Nº do contrato de câmbio" inputMode="numeric" maxLength={20} value={ex.n_cont_cambio} ajuda="Opcional. Só números."
                    onChange={(e) => mudaEx('n_cont_cambio', e.target.value.replace(/\D/g, ''))} />
                  <Campo className="sm:col-span-2" rotulo="Valor da fatura (na moeda estrangeira)" inputMode="decimal" placeholder="0,00" value={ex.v_serv_moeda} ajuda="Opcional."
                    onChange={(e) => mudaEx('v_serv_moeda', e.target.value.replace(/[^0-9.,]/g, ''))}
                    onBlur={() => ex.v_serv_moeda && mudaEx('v_serv_moeda', formatarNumero(ex.v_serv_moeda))} />
                  <label className="flex items-center gap-2 text-sm sm:col-span-6">
                    <input type="checkbox" checked={ex.mdic === '1'} onChange={(e) => mudaEx('mdic', e.target.checked ? '1' : '0')} />
                    Compartilhar esta nota com a Secretaria de Comércio Exterior (MDIC)
                  </label>
                </div>
              )}
              <label className="block sm:col-span-6">
                <span className="mb-1 block text-sm font-medium text-slate-700">Informações complementares</span>
                <textarea rows={3} maxLength={2000} value={ex.info_compl} onChange={(e) => mudaEx('info_compl', e.target.value)}
                  placeholder="Ex.: número do pedido, contrato, dados bancários para pagamento"
                  className="w-full rounded-xl border border-slate-200 bg-white px-3.5 py-2.5 text-sm text-slate-900 shadow-sm outline-none transition hover:border-slate-300 focus:border-emerald-500 focus:ring-4 focus:ring-emerald-100" />
                <span className="mt-1 block text-xs text-slate-500">{ex.info_compl.length}/2000 caracteres. Aparece na nota.</span>
              </label>
              <Secao titulo="Dedução ou redução da base do ISS" ajuda="Ex.: materiais na construção civil, repasses. Não vale para imunidade, exportação ou não incidência.">
                {deducaoPermitida ? (
                  <>
                    <Escolha className="sm:col-span-2" rotulo="Tipo" value={ex.ajuste_tipo} onChange={(e) => mudaEx('ajuste_tipo', e.target.value)}
                      opcoes={[['p', 'Percentual'], ['v', 'Valor em R$']]} />
                    <CampoNumero className="sm:col-span-2" rotulo={ex.ajuste_tipo === 'p' ? 'Percentual deduzido' : 'Valor deduzido'} unidade={ex.ajuste_tipo === 'p' ? '%' : 'R$'}
                      valor={ex.ajuste} mudar={(v) => mudaEx('ajuste', v)} />
                  </>
                ) : (
                  <p className="text-sm text-slate-600 sm:col-span-6">Não disponível para este serviço: pela regra do portal (E0455), empresa do Simples (ME/EPP) só pode deduzir a base do ISS em alguns serviços (construção civil, saúde, intermediação, agenciamento e outros).</p>
                )}
              </Secao>
              <Secao titulo="Situação especial do ISS" ajuda="Só preencha se a nota tiver imunidade, decisão que suspende o ISS ou benefício da prefeitura.">
                {imune && (
                  <Escolha className="sm:col-span-6" rotulo="Tipo de imunidade" obrigatorio value={ex.tp_imunidade} onChange={(e) => mudaEx('tp_imunidade', e.target.value)} opcoes={IMUNIDADES} />
                )}
                <Escolha className="sm:col-span-3" rotulo="Exigibilidade suspensa" value={ex.exig_susp_tipo} onChange={(e) => mudaEx('exig_susp_tipo', e.target.value)}
                  opcoes={[['', 'Não'], ['1', 'Sim, por decisão judicial'], ['2', 'Sim, por processo administrativo']]} />
                {ex.exig_susp_tipo && (
                  <Campo className="sm:col-span-3" rotulo="Número do processo" obrigatorio inputMode="numeric" maxLength={30} value={ex.exig_susp_processo} ajuda="Só números (até 30). O Drux completa com zeros à esquerda."
                    onChange={(e) => mudaEx('exig_susp_processo', e.target.value.replace(/\D/g, ''))} />
                )}
                <Campo className="sm:col-span-2" rotulo="Nº do benefício municipal" inputMode="numeric" maxLength={14} value={ex.bm_numero} onChange={(e) => mudaEx('bm_numero', e.target.value.replace(/\D/g, ''))}
                  ajuda="14 dígitos, dado pela prefeitura ao cadastrar o benefício no portal." />
                {ex.bm_numero && (
                  <>
                    <Escolha className="sm:col-span-2" rotulo="Redução da base" value={ex.bm_tipo} onChange={(e) => mudaEx('bm_tipo', e.target.value)}
                      opcoes={[['p', 'Percentual'], ['v', 'Valor em R$']]} />
                    <CampoNumero className="sm:col-span-2" rotulo="Redução" unidade={ex.bm_tipo === 'p' ? '%' : 'R$'} valor={ex.bm_red} mudar={(v) => mudaEx('bm_red', v)}
                      ajuda="Deixe vazio se o benefício não reduz a base." />
                  </>
                )}
              </Secao>
              <Secao titulo="Intermediário" ajuda="Quem intermediou o serviço (ex.: agência). Precisa estar cadastrado em Clientes.">
                <Escolha className="sm:col-span-6" rotulo="Intermediário" value={ex.interm_cliente_id} onChange={(e) => mudaEx('interm_cliente_id', e.target.value)}
                  opcoes={[['', 'Nenhum'], ...clientes.filter((c) => c.id !== clienteId).map((c) => [String(c.id), `${c.nome}${c.documento ? ` (${documento(c.documento)})` : ''}`] as [string, string])]} />
              </Secao>
              {obraPermitida && (
              <Secao titulo="Obra (construção civil)">
                <Escolha className="sm:col-span-2" rotulo="Identificação" value={ex.obra_tipo} onChange={(e) => mudaEx('obra_tipo', e.target.value)}
                  opcoes={[['cno', 'CNO (Cadastro Nacional de Obras)'], ['cib', 'CIB (Cadastro Imobiliário Brasileiro)']]} />
                <Campo className="sm:col-span-2" rotulo={ex.obra_tipo === 'cno' ? 'Número do CNO' : 'Código CIB'} maxLength={30} value={ex.obra_codigo} onChange={(e) => mudaEx('obra_codigo', e.target.value)} />
                <Campo className="sm:col-span-2" rotulo="Inscrição imobiliária" maxLength={30} value={ex.obra_insc_imob} onChange={(e) => mudaEx('obra_insc_imob', e.target.value)} ajuda="Opcional." />
              </Secao>
              )}
              {eventoPermitido && (
              <Secao titulo="Evento" ajuda="Para serviços ligados a um evento (feira, show, congresso).">
                <Campo className="sm:col-span-6" rotulo="Nome do evento" maxLength={255} value={ex.ev_nome} onChange={(e) => mudaEx('ev_nome', e.target.value)} />
                {ex.ev_nome && (
                  <>
                    <Campo className="sm:col-span-2" rotulo="Início" type="date" obrigatorio value={ex.ev_dt_ini} onChange={(e) => mudaEx('ev_dt_ini', e.target.value)} />
                    <Campo className="sm:col-span-2" rotulo="Fim" type="date" obrigatorio value={ex.ev_dt_fim} onChange={(e) => mudaEx('ev_dt_fim', e.target.value)} />
                    <Campo className="sm:col-span-2" rotulo="Código do evento" maxLength={30} value={ex.ev_id} onChange={(e) => mudaEx('ev_id', e.target.value)} ajuda="Se não tiver, informe o endereço." />
                    {!ex.ev_id && (
                      <>
                        <Campo className="sm:col-span-2" rotulo="CEP" obrigatorio maxLength={9} value={ex.ev_cep} onChange={(e) => mudaEx('ev_cep', e.target.value.replace(/\D/g, ''))} />
                        <Campo className="sm:col-span-4" rotulo="Rua" obrigatorio value={ex.ev_logradouro} onChange={(e) => mudaEx('ev_logradouro', e.target.value)} />
                        <Campo className="sm:col-span-2" rotulo="Número" value={ex.ev_numero} onChange={(e) => mudaEx('ev_numero', e.target.value)} />
                        <Campo className="sm:col-span-4" rotulo="Bairro" obrigatorio value={ex.ev_bairro} onChange={(e) => mudaEx('ev_bairro', e.target.value)} />
                      </>
                    )}
                  </>
                )}
              </Secao>
              )}
              {ex.local !== 'empresa' && <div className="sm:col-span-6"><Aviso>Quando o serviço é prestado em outro lugar, o ISS pode ser devido em outra cidade, conforme o tipo de serviço (LC 116). Confirme com seu contador.</Aviso></div>}
            </div>
          )}
        </Cartao>

        <Erros lista={erros} />

        {previa && !previa.ok && <Erros lista={previa.mensagens} />}
        {previa?.ok && (
          <Cartao className="border-emerald-300 ring-4 ring-emerald-50">
            <div className="mb-4 flex items-center gap-2"><ClipboardCheck className="h-5 w-5 text-emerald-600" /><h2 className="font-semibold text-slate-900">Confira antes de enviar</h2></div>
            <dl className="grid gap-x-6 gap-y-2.5 rounded-xl bg-slate-50 p-4 text-sm sm:grid-cols-2">
              <dt className="text-slate-500">Cliente</dt><dd>{previa.tomador}</dd>
              <dt className="text-slate-500">Serviço</dt><dd>{previa.servico}</dd>
              <dt className="text-slate-500">Descrição</dt><dd>{previa.descricao}</dd>
              <dt className="text-slate-500">Data do serviço (competência)</dt><dd>{data(competencia)}</dd>
              <dt className="text-slate-500">Valor</dt><dd className="font-semibold">{reais(previa.valor)}</dd>
              <dt className="text-slate-500">ISS</dt><dd>{TP_RET_ISS[previa.tp_ret_issqn ?? 1]}{previa.aliquota_iss ? ` (${formatarNumero(previa.aliquota_iss)}%)` : ''}</dd>
              {Number(previa.descontos) > 0 && <><dt className="text-slate-500">Descontos</dt><dd>{reais(previa.descontos!)}</dd></>}
              <dt className="text-slate-500">Local da prestação</dt><dd>{previa.local_prestacao?.startsWith('Exterior') ? previa.local_prestacao : `Município ${previa.local_prestacao}`}</dd>
              {previa.info_compl && <><dt className="text-slate-500">Informações complementares</dt><dd className="whitespace-pre-wrap">{previa.info_compl}</dd></>}
              {Number(previa.total_retido_federal) > 0 && <><dt className="text-slate-500">Tributos federais retidos</dt><dd>{reais(previa.total_retido_federal!)}</dd></>}
              <dt className="text-slate-500">Valor líquido a receber</dt><dd className="font-semibold">{reais(previa.valor_liquido ?? previa.valor ?? '0')}</dd>
              <dt className="text-slate-500">IBS/CBS</dt><dd>{previa.com_ibscbs ? 'Informado' : 'Não informado'}</dd>
            </dl>
            <div className="mt-3"><PendenciasFiscais itens={previa.pendencias ?? []} ciente={ciente} mudar={setCiente} /></div>
            {previa.ambiente === 'producao' && <div className="mt-3"><Aviso tipo="atencao">Ambiente de produção: esta é uma nota real, com validade jurídica. Confira todos os dados antes de emitir.</Aviso></div>}
            {previa.ambiente === 'restrita' && <div className="mt-3"><Aviso>Ambiente de testes: esta nota não terá validade jurídica.</Aviso></div>}
            {!previa.tem_certificado && <div className="mt-3"><Aviso tipo="atencao">Falta o certificado digital. <Link className="underline" to="/empresa">Enviar agora</Link></Aviso></div>}
          </Cartao>
        )}

        <div className="sticky bottom-[4.75rem] z-20 -mx-4 flex justify-end gap-3 border-t border-slate-200/70 bg-slate-50/90 px-4 py-3 backdrop-blur-md md:static md:mx-0 md:border-0 md:bg-transparent md:p-0 md:backdrop-blur-none [&>button]:w-full md:[&>button]:w-auto">
          {!previa?.ok
            ? <Botao onClick={revisar} carregando={carregando} disabled={!clienteId || !servicoId || !valor || !competencia}>Revisar nota</Botao>
            : <Botao onClick={emitir} carregando={carregando} disabled={!previa.tem_certificado || falta}>{carregando ? 'Enviando ao portal…' : 'Emitir nota'}</Botao>}
        </div>
      </div>
    </>
  )
}

function Resultado({ nota, recomecar }: { nota: Nota; recomecar: () => void }) {
  const ok = nota.situacao === 'autorizada'
  return (
    <>
      <Titulo>{ok ? 'Nota emitida!' : nota.situacao === 'pendente' ? 'Aguardando o portal' : 'O portal recusou a nota'}</Titulo>
      <Cartao className="space-y-4">
        <div className="flex items-center gap-3"><Situacao s={nota.situacao} />{nota.numero_nfse && <span className="text-sm">Nota nº {nota.numero_nfse}</span>}<span className="text-sm text-slate-500">DPS nº {nota.numero_dps}</span></div>
        {ok && <p className="text-sm text-slate-600">{nota.cliente} · {reais(nota.valor)}</p>}
        {nota.situacao === 'pendente' && <Aviso tipo="atencao">O portal nacional está instável. A nota foi guardada e pode ser conferida em "Minhas notas" sem risco de sair duplicada.</Aviso>}
        <Erros lista={nota.erros.map(textoErro)} />
        <div className="flex flex-wrap gap-3">
          {ok && <Botao onClick={() => window.open(`/notas/${nota.id}/pdf`, '_blank')}>Abrir PDF (DANFSe)</Botao>}
          {ok && <Botao tipo="secundario" onClick={() => baixarArquivo(`/notas/${nota.id}/xml`, `${nota.chave}.xml`)}>Baixar XML</Botao>}
          <Botao tipo="secundario" onClick={recomecar}>Emitir outra</Botao>
          <Link to="/notas" className="self-center text-sm text-emerald-700 underline">Ver minhas notas</Link>
        </div>
      </Cartao>
    </>
  )
}

function Secao({ titulo, ajuda, children }: { titulo: string; ajuda?: string; children: React.ReactNode }) {
  return (
    <div className="grid gap-4 border-t border-slate-200 pt-4 sm:col-span-6 sm:grid-cols-6">
      <div className="sm:col-span-6">
        <p className="text-sm font-medium">{titulo}</p>
        {ajuda && <p className="text-xs text-slate-500">{ajuda}</p>}
      </div>
      {children}
    </div>
  )
}
