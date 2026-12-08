import { useEffect, useState } from 'react'
import { api, data, ErroApi, formatarNumero, paraNumero, soDigitos } from '../api'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Titulo } from '../ui'

type EmpresaDados = {
  cnpj: string; razao_social: string; nome_fantasia?: string | null; cod_municipio: string; uf?: string | null
  op_simples: number; reg_ap_trib_sn?: number | null; reg_esp_trib: number; inscricao_municipal?: string | null
  informar_im: boolean; fone?: string | null; email?: string | null; ambiente: string; serie: string
  numero_inicial: number; p_tot_trib_sn?: string | null; proximo_numero?: number
}
type Cert = { titular: string; cnpj?: string; validade: string; dias_restantes: number; emissor: string } | null

const NOVA: EmpresaDados = { cnpj: '', razao_social: '', cod_municipio: '', op_simples: 3, reg_ap_trib_sn: 1, reg_esp_trib: 0, informar_im: false, ambiente: 'restrita', serie: '1', numero_inicial: 1 }

export default function Empresa() {
  const [f, setF] = useState<EmpresaDados | null>(null)
  const [existe, setExiste] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [msg, setMsg] = useState('')
  const [carregando, setCarregando] = useState(false)
  const [buscarAgora, setBuscarAgora] = useState(0)

  async function aplicarNumeracao(serie: string, proximo: number) {
    const { proximo_numero: _p, ...atual } = f!
    void _p
    const salva = await api.put('/empresa', { ...atual, serie, numero_inicial: proximo, p_tot_trib_sn: paraNumero(f!.p_tot_trib_sn) })
    setF({ ...salva, p_tot_trib_sn: formatarNumero(salva.p_tot_trib_sn) })
  }

  useEffect(() => {
    api.get('/empresa').then((e) => { setF(e ? { ...e, p_tot_trib_sn: formatarNumero(e.p_tot_trib_sn) } : NOVA); setExiste(!!e) }).catch(() => setF(NOVA))
  }, [])
  if (!f) return <p className="text-slate-500">Carregando…</p>
  const set = (k: keyof EmpresaDados) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value })

  async function buscarCnpj() {
    const d = soDigitos(f!.cnpj)
    if (d.length !== 14) return
    setMsg('Buscando dados do CNPJ…')
    try {
      const r = await api.get(`/cnpj/${d}`)
      setF((x) => x && ({ ...x, razao_social: r.razao_social, nome_fantasia: r.nome_fantasia, cod_municipio: r.cod_municipio, uf: r.uf, email: x.email || r.email, fone: x.fone || r.fone }))
      setMsg('Dados preenchidos pelo CNPJ. Confira o regime tributário com seu contador.')
    } catch { setMsg('') }
  }

  async function salvar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setMsg(''); setCarregando(true)
    try {
      const { proximo_numero: _pn, ...base } = f!
      void _pn
      const d = { ...base, op_simples: Number(f!.op_simples), reg_ap_trib_sn: f!.reg_ap_trib_sn ? Number(f!.reg_ap_trib_sn) : null,
        reg_esp_trib: Number(f!.reg_esp_trib), numero_inicial: Number(f!.numero_inicial),
        p_tot_trib_sn: paraNumero(f!.p_tot_trib_sn) }
      const salva = await api.put('/empresa', d); setF({ ...salva, p_tot_trib_sn: formatarNumero(salva.p_tot_trib_sn) }); setExiste(true)
      if (salva.trocou_ambiente) {
        setMsg(`Dados salvos. Ambiente trocado para ${salva.ambiente === 'producao' ? 'produção' : 'testes'}: buscando a numeração deste ambiente no portal…`)
        setBuscarAgora((x) => x + 1)
      } else setMsg('Dados salvos.')
    } catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }

  return (
    <>
      <Titulo sub="Dados que vão como prestador em todas as notas.">Minha empresa</Titulo>
      <Cartao>
        <form onSubmit={salvar} className="grid gap-4 sm:grid-cols-6">
          <Campo className="sm:col-span-2" rotulo="CNPJ" required value={f.cnpj} onChange={set('cnpj')} onBlur={buscarCnpj} disabled={existe} />
          <Campo className="sm:col-span-4" rotulo="Razão social" required value={f.razao_social} onChange={set('razao_social')} />
          <Campo className="sm:col-span-2" rotulo="Código IBGE do município" required value={f.cod_municipio} onChange={set('cod_municipio')} ajuda="Brasília: 5300108" />
          <Campo className="sm:col-span-1" rotulo="UF" value={f.uf ?? ''} onChange={set('uf')} />
          <Campo className="sm:col-span-3" rotulo="E-mail" type="email" value={f.email ?? ''} onChange={set('email')} />
          <Escolha className="sm:col-span-3" rotulo="Regime tributário" value={f.op_simples} onChange={set('op_simples')}
            opcoes={[[2, 'MEI'], [3, 'Simples Nacional (ME/EPP)'], [1, 'Não optante (Presumido/Real)']]} />
          {Number(f.op_simples) === 3 && (
            <Escolha className="sm:col-span-3" rotulo="Apuração no Simples" value={f.reg_ap_trib_sn ?? 1} onChange={set('reg_ap_trib_sn')}
              opcoes={[[1, 'Tributos federais e municipais pelo Simples'], [2, 'Federais pelo Simples, ISS por fora'], [3, 'Federais e municipais por fora']]} />
          )}
          {Number(f.op_simples) !== 1 && (
            <CampoNumero className="sm:col-span-2" rotulo="Carga do Simples" unidade="%" valor={f.p_tot_trib_sn ?? ''} mudar={(v) => setF({ ...f, p_tot_trib_sn: v })}
              ajuda="Percentual aproximado informado na nota." />
          )}
          <Campo className="sm:col-span-2" rotulo="Inscrição municipal" value={f.inscricao_municipal ?? ''} onChange={set('inscricao_municipal')} />
          <label className="flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" checked={f.informar_im} onChange={(e) => setF({ ...f, informar_im: e.target.checked })} />
            Informar inscrição municipal na nota
          </label>
          <details className="sm:col-span-6">
            <summary className="cursor-pointer text-sm font-medium text-slate-700">Configurações avançadas</summary>
            <div className="mt-3 grid gap-4 sm:grid-cols-3">
              <Escolha rotulo="Ambiente" value={f.ambiente} onChange={set('ambiente')}
                opcoes={[['restrita', 'Testes (sem validade jurídica)'], ['producao', 'Produção (notas reais)']]} />
              <Campo rotulo="Série da DPS" value={f.serie} onChange={set('serie')} />
              <Campo rotulo="Próximo número da DPS" type="number" min={1} value={f.numero_inicial} onChange={set('numero_inicial')}
                ajuda="Preenchido pela busca no portal (quadro Numeração, abaixo)." />
            </div>
          </details>
          {msg && <p className="text-sm text-emerald-700 sm:col-span-6">{msg}</p>}
          <div className="sm:col-span-6"><Erros lista={erros} /></div>
          <div className="flex justify-end sm:col-span-6"><Botao carregando={carregando}>Salvar</Botao></div>
        </form>
      </Cartao>
      {existe && <Certificado aoEnviar={() => setBuscarAgora((x) => x + 1)} />}
      {existe && <Numeracao serie={f.serie} proximo={f.proximo_numero ?? f.numero_inicial} ambiente={f.ambiente} buscarAgora={buscarAgora} aplicar={aplicarNumeracao} />}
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
      <h2 className="mb-1 text-lg font-semibold">Certificado digital A1</h2>
      <p className="mb-4 text-sm text-slate-500">É com ele que o app assina e envia as notas ao Portal Nacional. Fica guardado criptografado.</p>
      {cert && !trocar ? (
        <div className="space-y-3">
          <dl className="grid grid-cols-3 gap-y-1 text-sm">
            <dt className="text-slate-500">Titular</dt><dd className="col-span-2">{cert.titular}</dd>
            <dt className="text-slate-500">Válido até</dt><dd className="col-span-2">{data(cert.validade)} ({cert.dias_restantes} dias)</dd>
          </dl>
          {cert.dias_restantes <= 30 && <Aviso tipo="atencao">O certificado vence em breve. Providencie a renovação.</Aviso>}
          {teste && <Aviso tipo={teste.ok ? 'ok' : 'erro'}>{teste.mensagem}</Aviso>}
          <div className="flex gap-2">
            <Botao onClick={testar} carregando={carregando}>Testar conexão com o portal</Botao>
            <Botao tipo="secundario" onClick={() => setTrocar(true)}>Trocar certificado</Botao>
          </div>
        </div>
      ) : (
        <form onSubmit={enviar} className="space-y-4">
          <label className="block">
            <span className="mb-1 block text-sm font-medium text-slate-700">Arquivo do certificado (.pfx ou .p12)</span>
            <input type="file" accept=".pfx,.p12" required onChange={(e) => setArquivo(e.target.files?.[0] ?? null)} className="text-sm" />
          </label>
          <Campo rotulo="Senha do certificado" type="password" required autoComplete="off" value={senha} onChange={(e) => setSenha(e.target.value)} />
          <label className="flex items-start gap-2 text-sm">
            <input type="checkbox" className="mt-1" checked={consentimento} onChange={(e) => setConsentimento(e.target.checked)} />
            <span>Autorizo o app a guardar este certificado de forma criptografada e a usá-lo somente para emitir, consultar, cancelar e substituir notas fiscais de serviço em nome da minha empresa, quando eu pedir. Posso remover a autorização a qualquer momento.</span>
          </label>
          <Erros lista={erros} />
          <div className="flex gap-2">
            <Botao carregando={carregando} disabled={!arquivo || !senha || !consentimento}>Enviar certificado</Botao>
            {cert && <Botao type="button" tipo="secundario" onClick={() => setTrocar(false)}>Voltar</Botao>}
          </div>
        </form>
      )}
    </Cartao>
  )
}

type ResultadoNumeracao = {
  fonte: string; ambiente: string; avisos: string[]
  series: { serie: string; ultimo: number; notas: number; canal: string; do_app: boolean }[]
  resumo: { documentos?: number; notas_emitidas?: number; ultima_nfse?: string | null; ultima_nfse_em?: string | null }
  sugestao: { serie: string; ultimo: number; proximo: number }
}

// Busca no portal a série e o último número de DPS já usados; o usuário confere e aplica.
function Numeracao({ serie, proximo, ambiente, buscarAgora, aplicar }: {
  serie: string; proximo: number; ambiente: string; buscarAgora: number; aplicar: (s: string, p: number) => Promise<void>
}) {
  const [r, setR] = useState<ResultadoNumeracao | null>(null)
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  const [aplicado, setAplicado] = useState(false)

  async function buscar() {
    setErros([]); setR(null); setAplicado(false); setCarregando(true)
    try { setR(await api.post('/empresa/descobrir-numeracao')) }
    catch (ex) { setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']) }
    finally { setCarregando(false) }
  }
  useEffect(() => { if (buscarAgora) buscar() }, [buscarAgora]) // eslint-disable-line react-hooks/exhaustive-deps

  const igual = r && r.sugestao.serie === serie && r.sugestao.proximo === Number(proximo)
  return (
    <Cartao className="mt-6">
      <h2 className="mb-1 text-lg font-semibold">Numeração das notas</h2>
      <p className="mb-4 text-sm text-slate-500">
        Hoje o app vai usar a <b>série {serie}</b>, começando no <b>número {proximo}</b>
        {ambiente === 'restrita' ? ' (ambiente de testes)' : ' (produção)'}.
        O app pode buscar no portal as notas que a empresa já emitiu e sugerir a numeração certa.
      </p>
      <Botao tipo="secundario" onClick={buscar} carregando={carregando}>{carregando ? 'Consultando o portal…' : 'Buscar no portal'}</Botao>
      {carregando && <p className="mt-2 text-xs text-slate-500">Pode levar até um minuto se a empresa tiver muitas notas.</p>}
      <div className="mt-3"><Erros lista={erros} /></div>
      {r && (
        <div className="mt-2 space-y-3">
          {r.avisos.map((a) => <Aviso key={a} tipo="atencao">{a}</Aviso>)}
          {r.resumo?.ultima_nfse && (
            <Aviso>
              No portal, a última nota da empresa é a <b>NFS-e nº {r.resumo.ultima_nfse}</b>
              {r.resumo.ultima_nfse_em ? ` (${data(r.resumo.ultima_nfse_em)})` : ''}. Esse é o número que aparece na lista do portal:
              ele é gerado pelo próprio portal, em sequência única para todas as notas da empresa.
              O app controla outro número, o da <b>DPS</b>, que segue a série escolhida. Por isso os dois são diferentes.
            </Aviso>
          )}
          {r.series.some((x) => x.ultimo) ? (
            <table className="w-full text-sm">
              <thead className="text-left text-slate-500"><tr><th className="py-1">Série da DPS</th><th>Onde foi emitida</th><th>Último nº de DPS</th><th>Notas</th></tr></thead>
              <tbody>{r.series.filter((x) => x.ultimo).map((x) => (
                <tr key={x.serie} className={`border-t ${x.do_app ? '' : 'text-slate-400'}`}>
                  <td className="py-1">{x.serie}</td><td>{x.canal}{x.do_app ? '' : ' (não usada pelo app)'}</td><td>{x.ultimo}</td><td>{x.notas || '—'}</td>
                </tr>
              ))}</tbody>
            </table>
          ) : <Aviso>Nenhuma nota encontrada para este CNPJ neste ambiente. Pode começar pela série {r.sugestao.serie}, número 1.</Aviso>}
          {igual || aplicado
            ? <Aviso tipo="ok">Tudo certo: a próxima nota sai na série {r.sugestao.serie}, número {r.sugestao.proximo}.</Aviso>
            : (
              <div className="flex flex-wrap items-center gap-3 rounded-lg bg-emerald-50 px-4 py-3">
                <span className="flex-1 text-sm">Sugestão: série <b>{r.sugestao.serie}</b>, próximo número <b>{r.sugestao.proximo}</b>.</span>
                <Botao onClick={async () => { await aplicar(r.sugestao.serie, r.sugestao.proximo); setAplicado(true) }}>Usar esta numeração</Botao>
              </div>
            )}
          <p className="text-xs text-slate-500">Se mesmo assim algum número já estiver em uso, o app pula para o seguinte sozinho na hora de emitir.</p>
        </div>
      )}
    </Cartao>
  )
}
