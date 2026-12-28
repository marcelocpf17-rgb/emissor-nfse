import { Building2, Hash, KeyRound } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { useLocation, useSearchParams } from 'react-router-dom'
import { api, data, documento, ErroApi, formatarNumero, paraNumero, soDigitos } from '../api'
import { ConexaoInter } from '../banco'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Titulo } from '../ui'
import { DeixarEmpresa, MeuContador } from '../contador'
import { MeuPlano, useModulos } from '../modulos'
import { CampoCidade } from '../cidade'

type EmpresaDados = {
  cnpj: string; razao_social: string; nome_fantasia?: string | null; cod_municipio: string; uf?: string | null
  op_simples: number; reg_ap_trib_sn?: number | null; apuracao_lucro?: string | null; reg_esp_trib: number; inscricao_municipal?: string | null
  informar_im: boolean; enviar_email_auto?: boolean; fone?: string | null; email?: string | null; ambiente: string; serie: string
  numero_inicial: number; p_tot_trib_sn?: string | null; proximo_numero?: number
}
// O campo "Próximo número" mostra o número que a próxima nota vai usar de verdade.
function normalizar(e: EmpresaDados): EmpresaDados {
  return { ...e, numero_inicial: e.proximo_numero ?? e.numero_inicial, p_tot_trib_sn: formatarNumero(e.p_tot_trib_sn) }
}

type Cert = { titular: string; cnpj?: string; validade: string; dias_restantes: number; emissor: string } | null

const NOVA: EmpresaDados = { cnpj: '', razao_social: '', cod_municipio: '', op_simples: 3, reg_ap_trib_sn: 1, reg_esp_trib: 0, informar_im: false, ambiente: 'restrita', serie: '1', numero_inicial: 1 }

/** Com ?nova, é o cadastro de mais uma empresa na mesma conta. */
export default function Empresa() {
  const nova = useSearchParams()[0].has('nova')
  return <DadosEmpresa key={String(nova)} nova={nova} />
}

function DadosEmpresa({ nova }: { nova: boolean }) {
  const { notas, financeiro, temNotas, consulta: soVer } = useModulos()
  const consulta = soVer && !nova        // o contador também pode cadastrar a empresa dele
  const [f, setF] = useState<EmpresaDados | null>(null)
  const [existe, setExiste] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [msg, setMsg] = useState('')
  const [carregando, setCarregando] = useState(false)
  const buscado = useRef('')   // último CNPJ consultado, para não repetir a busca
  const [buscarAgora, setBuscarAgora] = useState(0)

  useEffect(() => {
    if (nova) return setF(NOVA)
    api.get('/empresa').then((e) => { setF(e ? normalizar(e) : NOVA); setExiste(!!e) }).catch(() => setF(NOVA))
  }, [nova])
  // o link "Convidar o contador" cai direto no cartão dele
  const { hash } = useLocation()
  useEffect(() => { if (existe && hash) document.getElementById(hash.slice(1))?.scrollIntoView() }, [existe, hash])
  if (!f) return <p className="text-slate-500">Carregando…</p>
  const set = (k: keyof EmpresaDados) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value })

  function mudarCnpj(e: React.ChangeEvent<HTMLInputElement>) {
    const v = e.target.value, d = soDigitos(v)
    const completou = d.length === 14 && d !== soDigitos(f!.cnpj)
    setF({ ...f!, cnpj: completou ? documento(d) : v })
    if (completou) buscarCnpj(d)
    else if (d !== soDigitos(f!.cnpj)) { buscado.current = ''; setMsg(''); setErros([]) }
  }

  async function buscarCnpj(d: string) {
    if (d.length !== 14 || d === buscado.current) return
    buscado.current = d
    setErros([]); setMsg('Buscando dados do CNPJ…')
    try {
      const r = await api.get(`/cnpj/${d}`)
      if (buscado.current !== d) return
      setF((x) => x && ({ ...x, razao_social: r.razao_social, nome_fantasia: r.nome_fantasia, cod_municipio: r.cod_municipio, uf: r.uf, email: x.email || r.email, fone: x.fone || r.fone,
        op_simples: r.op_simples ?? x.op_simples }))
      const regime: Record<number, string> = { 1: 'não optante pelo Simples', 2: 'MEI', 3: 'optante pelo Simples Nacional (ME/EPP)' }
      setMsg(r.op_simples
        ? `Dados preenchidos pelo CNPJ. Pelo cadastro da Receita, a empresa é ${regime[r.op_simples]}. Escolha abaixo a "Apuração no Simples" e confirme com seu contador.`
        : 'Dados preenchidos pelo CNPJ. Confira o regime tributário com seu contador.')
    } catch (ex) {
      if (buscado.current !== d) return
      buscado.current = ''
      setMsg(''); setErros(ex instanceof ErroApi ? ex.mensagens : ['Não foi possível consultar o CNPJ agora. Preencha manualmente.'])
    }
  }

  async function salvar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setMsg(''); setCarregando(true)
    try {
      const { proximo_numero: _pn, ...base } = f!
      void _pn
      const d = { ...base, op_simples: Number(f!.op_simples), reg_ap_trib_sn: f!.reg_ap_trib_sn ? Number(f!.reg_ap_trib_sn) : null,
        apuracao_lucro: Number(f!.op_simples) === 1 ? (f!.apuracao_lucro || 'presumido') : null,
        reg_esp_trib: Number(f!.reg_esp_trib), numero_inicial: Number(f!.numero_inicial),
        p_tot_trib_sn: paraNumero(f!.p_tot_trib_sn) }
      if (nova) { await api.post('/empresas', d); window.location.href = '/empresa'; return }
      const salva = await api.put('/empresa', d); setF(normalizar(salva)); setExiste(true)
      setMsg('Dados salvos.')
    } catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }

  return (
    <>
      <Titulo sub={notas ? 'Dados que vão como prestador em todas as notas.' : 'Dados da empresa e do plano.'}>{nova ? 'Cadastrar outra empresa' : consulta ? 'Dados da empresa' : 'Minha empresa'}</Titulo>
      {nova && <div className="mb-6"><Aviso>Ela fica na sua conta, separada da atual: certificado, clientes, serviços e notas são próprios. Você troca de empresa pelo nome no alto da tela.</Aviso></div>}
      {consulta && <div className="mb-6"><Aviso>Seu acesso é de contador, só para consulta. Só a empresa pode mudar estes dados.</Aviso></div>}
      <Cartao>
        <Secao Icone={Building2} titulo="Dados da empresa" />
        <form onSubmit={salvar}><fieldset disabled={consulta} className="grid gap-4 sm:grid-cols-6">
          <Campo className="sm:col-span-2" rotulo="CNPJ" required value={f.cnpj} onChange={mudarCnpj} onBlur={() => buscarCnpj(soDigitos(f.cnpj))} disabled={existe} />
          <Campo className="sm:col-span-4" rotulo="Razão social" required value={f.razao_social} onChange={set('razao_social')} />
          <CampoCidade className="sm:col-span-3" rotulo="Cidade da empresa" obrigatorio codigo={f.cod_municipio ?? ''} uf={f.uf}
            mudar={(cod, _nome, uf) => setF({ ...f, cod_municipio: cod, uf })} />
          <Campo className="sm:col-span-3" rotulo="E-mail" type="email" value={f.email ?? ''} onChange={set('email')} />
          <Escolha className="sm:col-span-3" obrigatorio rotulo="Regime tributário" value={f.op_simples} onChange={set('op_simples')}
            opcoes={[[2, 'MEI'], [3, 'Simples Nacional (ME/EPP)'], [1, 'Não optante (Presumido/Real)']]} />
          {notas && Number(f.op_simples) === 3 && (
            <Escolha className="sm:col-span-3" obrigatorio rotulo="Apuração no Simples" value={f.reg_ap_trib_sn ?? 1} onChange={set('reg_ap_trib_sn')}
              opcoes={[[1, 'Tudo pelo Simples (DAS)'], [2, 'Federais pelo Simples, ISS por fora'], [3, 'Federais e ISS por fora']]}
              ajuda="Campo exigido pelo portal. Se a empresa ultrapassou o sublimite, o ISS é pago por fora (2ª opção). Confirme com seu contador." />
          )}
          {notas && Number(f.op_simples) === 1 && (
            <Escolha className="sm:col-span-3" obrigatorio rotulo="Apuração do lucro" value={f.apuracao_lucro ?? 'presumido'} onChange={set('apuracao_lucro')}
              opcoes={[['presumido', 'Lucro presumido'], ['real', 'Lucro real']]}
              ajuda="Usada para sugerir as alíquotas de PIS e COFINS nos serviços. Confirme com seu contador." />
          )}
          {Number(f.op_simples) !== 1 && (
            <CampoNumero className="sm:col-span-2" rotulo="Carga do Simples" unidade="%" valor={f.p_tot_trib_sn ?? ''} mudar={(v) => setF({ ...f, p_tot_trib_sn: v })}
              ajuda={notas ? 'Percentual aproximado informado na nota.' : 'Percentual aproximado, usado para estimar o imposto na margem.'} />
          )}
          {notas && <>
          <Campo className="sm:col-span-2" rotulo="Inscrição municipal" value={f.inscricao_municipal ?? ''} onChange={set('inscricao_municipal')} />
          <label className="flex cursor-pointer items-center gap-2 text-sm sm:col-span-2 sm:mt-6">
            <input type="checkbox" checked={f.informar_im} onChange={(e) => setF({ ...f, informar_im: e.target.checked })} />
            Informar inscrição municipal na nota
          </label>
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm transition hover:bg-slate-50 sm:col-span-6">
            <input type="checkbox" className="mt-1" checked={f.enviar_email_auto !== false} onChange={(e) => setF({ ...f, enviar_email_auto: e.target.checked })} />
            <span>Enviar a nota por e-mail ao cliente assim que for autorizada
              <span className="block text-xs text-slate-500">Vão o PDF e o XML para o e-mail do cadastro do cliente. As respostas do cliente chegam no e-mail da empresa.</span></span>
          </label>
          </>}
          {msg && <p className="text-sm text-emerald-700 sm:col-span-6">{msg}</p>}
          <div className="sm:col-span-6"><Erros lista={erros} /></div>
          {!consulta && <div className="flex justify-end border-t border-slate-100 pt-4 sm:col-span-6"><Botao carregando={carregando}>Salvar</Botao></div>}
        </fieldset></form>
      </Cartao>
      {existe && !consulta && (notas || temNotas) && <Certificado aoEnviar={() => setBuscarAgora((x) => x + 1)} />}
      {existe && !consulta && (notas || temNotas) && <Numeracao empresa={f} atualizar={(e) => setF(normalizar(e))} buscarAgora={buscarAgora} />}
      {existe && !consulta && <MeuContador financeiro={financeiro} />}
      {existe && consulta && <DeixarEmpresa />}
      {existe && !consulta && financeiro && <ConexaoInter />}
      {existe && !consulta && <MeuPlano />}
    </>
  )
}

function Certificado({ aoEnviar }: { aoEnviar: () => void }) {
  const [cert, setCert] = useState<Cert>(null)
  const [arquivo, setArquivo] = useState<File | null>(null)
  const [senha, setSenha] = useState('')
  const [consentimento, setConsentimento] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [teste, setTeste] = useState<{ ok: boolean; mensagem: string } | null>(null)
  const [carregando, setCarregando] = useState(false)
  const [trocar, setTrocar] = useState(false)
  useEffect(() => { api.get('/certificado').then(setCert).catch(() => {}) }, [])

  async function enviar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setCarregando(true)
    const fd = new FormData()
    fd.append('arquivo', arquivo!); fd.append('senha', senha); fd.append('consentimento', String(consentimento))
    try { setCert(await api.post('/certificado', fd)); setTrocar(false); setSenha(''); setArquivo(null); aoEnviar() }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }

  async function testar() {
    setCarregando(true); setTeste(null)
    try { setTeste(await api.post('/certificado/testar')) }
    catch (ex) { setTeste({ ok: false, mensagem: ex instanceof ErroApi ? ex.mensagens.join(' ') : 'Erro inesperado.' }) }
    finally { setCarregando(false) }
  }

  return (
    <Cartao className="mt-6">
      <Secao Icone={KeyRound} titulo="Certificado digital A1" sub="É com ele que o app assina e envia as notas ao Portal Nacional. Fica guardado criptografado." />
      {cert && !trocar ? (
        <div className="space-y-3">
          <dl className="grid grid-cols-3 gap-x-4 gap-y-2.5 rounded-xl bg-slate-50 p-4 text-sm">
            <dt className="text-slate-500">Titular</dt><dd className="col-span-2">{cert.titular}</dd>
            <dt className="text-slate-500">Válido até</dt><dd className="col-span-2">{data(cert.validade)} ({cert.dias_restantes} dias)</dd>
          </dl>
          {cert.dias_restantes <= 30 && <Aviso tipo="atencao">O certificado vence em breve. Providencie a renovação.</Aviso>}
          {teste && <Aviso tipo={teste.ok ? 'ok' : 'erro'}>{teste.mensagem}</Aviso>}
          <div className="flex flex-wrap gap-2">
            <Botao onClick={testar} carregando={carregando}>Testar conexão com o portal</Botao>
            <Botao tipo="secundario" onClick={() => setTrocar(true)}>Trocar certificado</Botao>
          </div>
        </div>
      ) : (
        <form onSubmit={enviar} className="space-y-4">
          <label className="block">
            <span className="mb-1.5 block text-[0.8rem] font-medium text-slate-600">Arquivo do certificado (.pfx ou .p12)</span>
            <input type="file" accept=".pfx,.p12" required onChange={(e) => setArquivo(e.target.files?.[0] ?? null)} className="block w-full rounded-xl border border-dashed border-slate-300 bg-slate-50/60 p-3" />
          </label>
          <Campo rotulo="Senha do certificado" type="password" required autoComplete="off" value={senha} onChange={(e) => setSenha(e.target.value)} />
          <label className="flex cursor-pointer items-start gap-3 rounded-xl border border-slate-200 px-4 py-3 text-sm leading-relaxed transition hover:bg-slate-50">
            <input type="checkbox" className="mt-1 shrink-0" checked={consentimento} onChange={(e) => setConsentimento(e.target.checked)} />
            <span>Autorizo o app a guardar este certificado de forma criptografada e a usá-lo somente para emitir, consultar, cancelar e substituir notas fiscais de serviço em nome da minha empresa, quando eu pedir. Posso remover a autorização a qualquer momento.</span>
          </label>
          <Erros lista={erros} />
          <div className="flex flex-wrap gap-2">
            <Botao carregando={carregando} disabled={!arquivo || !senha || !consentimento}>Enviar certificado</Botao>
            {cert && <Botao type="button" tipo="secundario" onClick={() => setTrocar(false)}>Voltar</Botao>}
          </div>
        </form>
      )}
    </Cartao>
  )
}

type ResultadoNumeracao = {
  fonte: string; confirmada: boolean; ambiente: string; avisos: string[]; serie: string; ultimo: number; proximo: number
  series: { serie: string; ultimo: number; notas: number; canal: string; do_drux: boolean }[]
  resumo: { documentos?: number; notas_emitidas?: number; ultima_nfse?: string | null; ultima_nfse_em?: string | null }
  empresa: EmpresaDados
}

// Ambiente, série e próximo número: tudo que muda aqui aparece na hora, sem precisar de Salvar.
function Numeracao({ empresa, atualizar, buscarAgora }: {
  empresa: EmpresaDados; atualizar: (e: EmpresaDados) => void; buscarAgora: number
}) {
  const [r, setR] = useState<ResultadoNumeracao | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [ok, setOk] = useState('')
  const [carregando, setCarregando] = useState(false)
  const [editando, setEditando] = useState(false)
  const [manual, setManual] = useState({ serie: empresa.serie, numero: String(empresa.numero_inicial) })
  useEffect(() => { if (!editando) setManual({ serie: empresa.serie, numero: String(empresa.numero_inicial) }) },
    [empresa.serie, empresa.numero_inicial, editando])

  async function buscar() {
    setErros([]); setOk(''); setR(null); setCarregando(true)
    try {
      const res: ResultadoNumeracao = await api.post('/empresa/descobrir-numeracao')
      setR(res); atualizar(res.empresa)
      if (res.confirmada) setOk(`Numeração atualizada: a próxima nota sai na série ${res.serie}, DPS nº ${res.proximo}.`)
    } catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }
  useEffect(() => { if (buscarAgora) buscar() }, [buscarAgora]) // eslint-disable-line react-hooks/exhaustive-deps

  async function trocarAmbiente(ambiente: string) {
    setErros([]); setOk(''); setR(null)
    try {
      atualizar(await api.put('/empresa/ambiente', { ambiente }))
      window.dispatchEvent(new Event('ambiente-trocado'))
      await buscar()
    }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
  }

  async function salvarManual() {
    setErros([])
    const { proximo_numero: _p, ...base } = empresa
    void _p
    try {
      const salva = await api.put('/empresa', { ...base, serie: manual.serie, numero_inicial: Number(manual.numero),
        p_tot_trib_sn: paraNumero(empresa.p_tot_trib_sn) })
      atualizar(salva); setEditando(false); setOk(`Numeração salva: série ${salva.serie}, próxima DPS nº ${salva.proximo_numero}.`)
    } catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
  }

  return (
    <Cartao className="mt-6">
      <Secao Icone={Hash} titulo="Numeração das notas" />
      <p className="-mt-2 mb-4 pl-[3.25rem] text-sm text-slate-500">
        O Drux emite pelo webservice do Portal Nacional com uma série própria (faixa 1 a 49999), separada das séries
        do site do Emissor Nacional e do sistema da prefeitura. O app confere no portal o último número usado e preenche sozinho.
      </p>
      <div className="grid gap-4 sm:grid-cols-3">
        <Escolha rotulo="Ambiente" value={empresa.ambiente} disabled={carregando} onChange={(e) => trocarAmbiente(e.target.value)}
          opcoes={[['restrita', 'Testes (sem validade jurídica)'], ['producao', 'Produção (notas reais)']]} />
        <Campo rotulo="Série do Drux" value={manual.serie} disabled={!editando}
          onChange={(e) => setManual({ ...manual, serie: e.target.value })} />
        <Campo rotulo="Próxima DPS nº" type="number" min={1} value={manual.numero} disabled={!editando}
          onChange={(e) => setManual({ ...manual, numero: e.target.value })} />
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {editando ? (
          <>
            <Botao onClick={salvarManual}>Salvar numeração</Botao>
            <Botao tipo="secundario" onClick={() => setEditando(false)}>Cancelar</Botao>
          </>
        ) : (
          <>
            <Botao tipo="secundario" onClick={buscar} carregando={carregando}>{carregando ? 'Consultando o portal…' : 'Conferir no portal'}</Botao>
            <Botao tipo="secundario" onClick={() => setEditando(true)} disabled={carregando}>Alterar manualmente</Botao>
          </>
        )}
      </div>
      {carregando && <p className="mt-2 text-xs text-slate-500">Pode levar até um minuto se a empresa tiver muitas notas.</p>}
      <div className="mt-3 space-y-3">
        <Erros lista={erros} />
        {ok && <Aviso tipo="ok">{ok}</Aviso>}
        {r?.resumo?.ultima_nfse && (
          <Aviso>
            No portal, a última nota da empresa é a <b>NFS-e nº {r.resumo.ultima_nfse}</b>
            {r.resumo.ultima_nfse_em ? ` (${data(r.resumo.ultima_nfse_em)})` : ''}. Esse número o portal gera em sequência
            para todas as notas da empresa e continua normalmente. O Drux controla outro número, o da <b>DPS</b>, na série dele.
          </Aviso>
        )}
        {r && r.series.some((x) => x.ultimo && !x.do_drux) && (
          <details className="text-sm">
            <summary className="cursor-pointer text-slate-600">Ver séries de outros canais encontradas no portal</summary>
            <table className="mt-2 w-full">
              <thead className="text-left text-xs uppercase tracking-wide text-slate-500"><tr><th className="py-1">Série</th><th>Onde foi emitida</th><th>Último nº de DPS</th></tr></thead>
              <tbody>{r.series.filter((x) => x.ultimo && !x.do_drux).map((x) => (
                <tr key={x.serie} className="border-t"><td className="py-1">{x.serie}</td><td>{x.canal}</td><td>{x.ultimo}</td></tr>
              ))}</tbody>
            </table>
          </details>
        )}
        {r?.avisos.filter((a) => !a.startsWith('As outras séries')).map((a) => <Aviso key={a} tipo="atencao">{a}</Aviso>)}
      </div>
    </Cartao>
  )
}

function Secao({ Icone, titulo, sub }: { Icone: typeof Hash; titulo: string; sub?: string }) {
  return (
    <div className="mb-5 flex items-start gap-3">
      <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600"><Icone className="h-5 w-5" /></span>
      <div className="pt-0.5">
        <h2 className="font-semibold text-slate-900">{titulo}</h2>
        {sub && <p className="mt-0.5 text-sm text-slate-500">{sub}</p>}
      </div>
    </div>
  )
}
