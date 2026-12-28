// Tela aberta pelo link do convite que a empresa mandou ao contador.
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, documento, mensagens, sessao } from '../api'
import { conviteGuardado, esquecerConvite, guardarConvite } from '../convite'
import { Aviso, Botao, Campo, Erros } from '../ui'
import { MolduraEntrada } from './Entrar'

type Dados = { empresa: string; cnpj: string; convidado_por: string; email: string }

export default function Convite() {
  const nav = useNavigate()
  const [link] = useState(() => window.location.hash.slice(1) || conviteGuardado()?.link || '')
  const [d, setD] = useState<Dados | null>(null)
  const [eu, setEu] = useState<string | null>(null)       // e-mail de quem está conectado
  const [pronto, setPronto] = useState(false)
  const [crc, setCrc] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)

  useEffect(() => {
    const conectado = sessao.token() ? api.get('/eu').then((u) => setEu(u.email)).catch(() => {}) : Promise.resolve()
    const convite = api.post('/convite/ver', { link }).then((r: Dados) => { setD(r); guardarConvite({ link, email: r.email }) })
      .catch((ex) => { esquecerConvite(); setErros(mensagens(ex)) })
    Promise.all([conectado, convite]).then(() => setPronto(true))
  }, [link])

  async function aceitar(e: React.FormEvent) {
    e.preventDefault(); setErros([]); setCarregando(true)
    try {
      await api.post('/convite/aceitar', { link, crc })
      esquecerConvite()
      window.location.href = '/servicos'
    } catch (ex) { setErros(mensagens(ex)); setCarregando(false) }
  }
  const ir = (para: string) => { sessao.sair(); nav(para) }

  return (
    <MolduraEntrada>
      <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Convite para o contador</h2>
      {!pronto ? <p className="mt-4 text-sm text-slate-500">Abrindo o convite…</p> : !d ? (
        <div className="mt-4 space-y-4"><Erros lista={erros} /><Link to="/" className="text-sm font-semibold text-emerald-700 hover:underline">Ir para o Drux</Link></div>
      ) : (
        <div className="mt-4 space-y-4">
          <p className="text-sm text-slate-600"><b>{d.convidado_por}</b> convidou você para acompanhar, como contador, a empresa <b>{d.empresa}</b> (CNPJ {documento(d.cnpj)}).</p>
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-600">
            <li>Confirme os códigos fiscais de cada serviço ou peça correção.</li>
            <li>Consulte as notas e baixe XML e PDF quando precisar.</li>
            <li>É grátis, e você não consegue emitir nem mudar nada da empresa.</li>
          </ul>
          {eu === d.email ? (
            <form onSubmit={aceitar} className="space-y-4">
              <Campo rotulo="Seu registro no CRC" required placeholder="DF-012345/O-1" value={crc} onChange={(e) => setCrc(e.target.value)}
                ajuda="Aparece para a empresa junto com as suas conferências." />
              <Erros lista={erros} />
              <Botao className="h-11 w-full" carregando={carregando}>Aceitar convite</Botao>
            </form>
          ) : (<>
            {eu && <Aviso tipo="atencao">Você está conectado com <b className="break-all">{eu}</b>, mas o convite é para <b className="break-all">{d.email}</b>.</Aviso>}
            <p className="text-sm text-slate-600">Para aceitar, entre com o e-mail <b className="break-all">{d.email}</b>.</p>
            <Botao className="h-11 w-full" onClick={() => ir('/entrar?cadastro')}>Criar conta grátis</Botao>
            <Botao tipo="secundario" className="h-11 w-full" onClick={() => ir('/entrar')}>Já tenho conta</Botao>
          </>)}
        </div>
      )}
    </MolduraEntrada>
  )
}
