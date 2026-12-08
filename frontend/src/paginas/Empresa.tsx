import { useEffect, useState } from 'react'
import { api, data, ErroApi, formatarNumero, paraNumero, soDigitos } from '../api'
import { Aviso, Botao, Campo, CampoNumero, Cartao, Erros, Escolha, Titulo } from '../ui'

type EmpresaDados = {
  cnpj: string; razao_social: string; nome_fantasia?: string | null; cod_municipio: string; uf?: string | null
  op_simples: number; reg_ap_trib_sn?: number | null; reg_esp_trib: number; inscricao_municipal?: string | null
  informar_im: boolean; fone?: string | null; email?: string | null; ambiente: string; serie: string
  numero_inicial: number; p_tot_trib_sn?: string | null
}
type Cert = { titular: string; cnpj?: string; validade: string; dias_restantes: number; emissor: string } | null

const NOVA: EmpresaDados = { cnpj: '', razao_social: '', cod_municipio: '', op_simples: 3, reg_ap_trib_sn: 1, reg_esp_trib: 0, informar_im: false, ambiente: 'restrita', serie: '1', numero_inicial: 1 }

export default function Empresa() {
  const [f, setF] = useState<EmpresaDados | null>(null)
  const [existe, setExiste] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [msg, setMsg] = useState('')
  const [carregando, setCarregando] = useState(false)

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
      const d = { ...f, op_simples: Number(f!.op_simples), reg_ap_trib_sn: f!.reg_ap_trib_sn ? Number(f!.reg_ap_trib_sn) : null,
        reg_esp_trib: Number(f!.reg_esp_trib), numero_inicial: Number(f!.numero_inicial),
        p_tot_trib_sn: paraNumero(f!.p_tot_trib_sn) }
      const salva = await api.put('/empresa', d); setF({ ...salva, p_tot_trib_sn: formatarNumero(salva.p_tot_trib_sn) }); setExiste(true); setMsg('Dados salvos.')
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
              <Campo rotulo="Primeiro número da DPS" type="number" min={1} value={f.numero_inicial} onChange={set('numero_inicial')}
                ajuda="Use se já emitiu notas por outro sistema com esta série." />
            </div>
          </details>
          {msg && <p className="text-sm text-emerald-700 sm:col-span-6">{msg}</p>}
          <div className="sm:col-span-6"><Erros lista={erros} /></div>
          <div className="flex justify-end sm:col-span-6"><Botao carregando={carregando}>Salvar</Botao></div>
        </form>
      </Cartao>
      {existe && <Certificado />}
    </>
  )
}

function Certificado() {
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
    try { setCert(await api.post('/certificado', fd)); setTrocar(false); setSenha(''); setArquivo(null) }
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
