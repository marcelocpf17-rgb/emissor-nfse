// Telas abertas pelos links do e-mail e avisos da conta (e-mail por confirmar, termos por aceitar).
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ErroApi, sessao } from '../api'
import { Aviso, Botao, Campo, Cartao, Erros } from '../ui'
import { MolduraEntrada } from './Entrar'
import { VERSAO } from './Legal'

const mensagens = (ex: unknown) => ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.']
const segredo = () => window.location.hash.slice(1)
const linkVerde = 'text-sm font-semibold text-emerald-700 hover:underline'

export function NovaSenha() {
  const [link] = useState(segredo)
  const [f, setF] = useState({ senha: '', repetida: '' })
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  const [feito, setFeito] = useState(false)

  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    if (f.senha !== f.repetida) return setErros(['As duas senhas estão diferentes. Digite de novo.'])
    setErros([]); setCarregando(true)
    try {
      await api.post('/auth/nova-senha', { link, senha: f.senha })
      sessao.sair()          // a troca encerra as sessões, inclusive a deste navegador
      setFeito(true)
    } catch (ex) { setErros(mensagens(ex)) } finally { setCarregando(false) }
  }

  return (
    <MolduraEntrada>
      <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Criar nova senha</h2>
      {feito ? (
        <div className="mt-4 space-y-4">
          <Aviso tipo="ok">Senha trocada. Entre com a senha nova. Os outros aparelhos conectados também vão pedir para entrar de novo.</Aviso>
          <Link to="/entrar" className={linkVerde}>Entrar no Drux</Link>
        </div>
      ) : (
        <form onSubmit={enviar} className="mt-6 space-y-4">
          <Campo rotulo="Nova senha" type="password" required minLength={8} autoComplete="new-password" ajuda="Pelo menos 8 caracteres."
            value={f.senha} onChange={(e) => setF({ ...f, senha: e.target.value })} />
          <Campo rotulo="Repita a nova senha" type="password" required autoComplete="new-password"
            value={f.repetida} onChange={(e) => setF({ ...f, repetida: e.target.value })} />
          <Erros lista={erros} />
          <Botao className="h-11 w-full" carregando={carregando}>Trocar senha</Botao>
          <p className="text-center"><Link to="/entrar?esqueci" className={linkVerde}>Pedir outro link</Link></p>
        </form>
      )}
    </MolduraEntrada>
  )
}

export function ConfirmarEmail() {
  const [estado, setEstado] = useState<'aguarde' | 'ok' | 'erro'>('aguarde')
  const [email, setEmail] = useState('')
  const [erros, setErros] = useState<string[]>([])
  useEffect(() => {
    api.post('/auth/confirmar-email', { link: segredo() }).then((r) => { setEmail(r.email); setEstado('ok') })
      .catch((ex) => { setErros(mensagens(ex)); setEstado('erro') })
  }, [])
  return (
    <MolduraEntrada>
      <h2 className="mb-4 text-2xl font-semibold tracking-tight text-slate-900">Confirmação do e-mail</h2>
      <div className="space-y-4">
        {estado === 'aguarde' && <p className="text-sm text-slate-500">Confirmando…</p>}
        {estado === 'ok' && <Aviso tipo="ok">E-mail confirmado. Você entra no Drux com <b className="break-all">{email}</b>.</Aviso>}
        <Erros lista={erros} />
        {estado !== 'aguarde' && <Link to="/" className={linkVerde}>Continuar no Drux</Link>}
      </div>
    </MolduraEntrada>
  )
}

/** Troca do e-mail de entrada (menu Segurança). */
export function TrocarEmail() {
  const [conta, setConta] = useState<{ email: string; segunda_etapa: boolean } | null>(null)
  const [aberto, setAberto] = useState(false)
  const [f, setF] = useState({ email: '', senha: '', codigo: '' })
  const [enviadoPara, setEnviadoPara] = useState('')
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  // lido ao abrir o formulário também: as duas etapas podem ter sido ligadas nesta mesma tela
  const carregar = () => api.get('/eu').then(setConta).catch((ex) => setErros(mensagens(ex)))
  useEffect(() => { carregar() }, [])

  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    setErros([]); setCarregando(true)
    try {
      await api.post('/conta/email', f)
      setEnviadoPara(f.email); setAberto(false); setF({ email: '', senha: '', codigo: '' })
    } catch (ex) { setErros(mensagens(ex)); setF({ ...f, codigo: '' }) } finally { setCarregando(false) }
  }

  return (
    <Cartao className="mb-6 space-y-4">
      <div>
        <h2 className="font-semibold text-slate-900">E-mail de entrada</h2>
        <p className="mt-0.5 text-sm text-slate-500">Você entra no Drux e recupera a senha com <b className="break-all text-slate-700">{conta?.email ?? '…'}</b>. Trocar não muda a senha, a empresa, o certificado nem as notas.</p>
      </div>
      {enviadoPara && <Aviso tipo="ok">Enviamos um link para <b className="break-all">{enviadoPara}</b>. A troca só vale depois que você abrir o link, em até 48 horas. Até lá, continue entrando com o e-mail atual.</Aviso>}
      {!aberto ? <><Erros lista={erros} /><Botao tipo="secundario" onClick={() => { setAberto(true); setEnviadoPara(''); setErros([]); carregar() }}>Trocar e-mail</Botao></> : (
        <form className="max-w-sm space-y-4" onSubmit={enviar}>
          <Campo rotulo="Novo e-mail" type="email" required autoComplete="off" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <Campo rotulo="Sua senha do Drux" type="password" required autoComplete="current-password" value={f.senha} onChange={(e) => setF({ ...f, senha: e.target.value })} />
          {conta?.segunda_etapa && <Campo rotulo="Código do aplicativo ou de reserva" required autoComplete="one-time-code" value={f.codigo} onChange={(e) => setF({ ...f, codigo: e.target.value })} />}
          <Erros lista={erros} />
          <div className="flex gap-2">
            <Botao carregando={carregando}>Enviar link ao novo e-mail</Botao>
            <Botao type="button" tipo="secundario" onClick={() => { setAberto(false); setErros([]) }}>Cancelar</Botao>
          </div>
        </form>
      )}
    </Cartao>
  )
}

/** Avisos no alto de todas as telas, até a pessoa resolver. */
export function AvisosDaConta({ email, faltaConfirmar, linkEnviado, faltaAceitar }: { email: string; faltaConfirmar: boolean; linkEnviado: boolean; faltaAceitar: boolean }) {
  const [aceito, setAceito] = useState(false)
  const [enviado, setEnviado] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)

  async function executar(acao: () => Promise<unknown>, depois: () => void) {
    setErros([]); setCarregando(true)
    try { await acao(); depois() } catch (ex) { setErros(mensagens(ex)) } finally { setCarregando(false) }
  }
  const mostrarTermos = faltaAceitar && !aceito
  if (!mostrarTermos && !faltaConfirmar) return null
  return (
    <div className="mb-6 space-y-3">
      {mostrarTermos && (
        <Aviso>
          <p>Leia os <Link className="font-semibold underline" to="/termos">Termos de Uso</Link> e a <Link className="font-semibold underline" to="/privacidade">Política de Privacidade</Link> do Drux. Para continuar usando o serviço, confirme que está de acordo.</p>
          <Botao className="mt-3" carregando={carregando} onClick={() => executar(() => api.post('/conta/termos', { versao: VERSAO }), () => setAceito(true))}>Li e aceito os Termos</Botao>
        </Aviso>
      )}
      {faltaConfirmar && (enviado
        ? <Aviso tipo="ok">Enviamos o link para <b className="break-all">{email}</b>. Ele vale por 48 horas. Se não chegar, confira a caixa de spam.</Aviso>
        : <Aviso tipo="atencao">
            <p>{linkEnviado ? <>Confirme o seu e-mail pelo link que enviamos para <b className="break-all">{email}</b>.</>
              : <>Falta confirmar o e-mail com que você entra no Drux, <b className="break-all">{email}</b>. Clique no botão para receber o link.</>} Isso libera o envio do certificado digital e a conexão com o banco, e garante que você consiga recuperar a senha.</p>
            <div className="mt-3 flex flex-wrap items-center gap-4">
              <Botao tipo="secundario" carregando={carregando} onClick={() => executar(() => api.post('/conta/confirmar-email'), () => setEnviado(true))}>{linkEnviado ? 'Enviar outro link' : 'Enviar o link'}</Botao>
              <Link to="/seguranca" className="font-semibold underline">Usar outro e-mail</Link>
            </div>
          </Aviso>)}
      <Erros lista={erros} />
    </div>
  )
}
