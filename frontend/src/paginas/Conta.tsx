// Telas abertas pelos links do e-mail e avisos da conta (e-mail por confirmar, termos por aceitar).
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, ErroApi, sessao } from '../api'
import { Aviso, Botao, Campo, Erros } from '../ui'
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
  const [erros, setErros] = useState<string[]>([])
  useEffect(() => {
    api.post('/auth/confirmar-email', { link: segredo() }).then(() => setEstado('ok'))
      .catch((ex) => { setErros(mensagens(ex)); setEstado('erro') })
  }, [])
  return (
    <MolduraEntrada>
      <h2 className="mb-4 text-2xl font-semibold tracking-tight text-slate-900">Confirmação do e-mail</h2>
      <div className="space-y-4">
        {estado === 'aguarde' && <p className="text-sm text-slate-500">Confirmando…</p>}
        {estado === 'ok' && <Aviso tipo="ok">E-mail confirmado. Obrigado!</Aviso>}
        <Erros lista={erros} />
        {estado !== 'aguarde' && <Link to="/" className={linkVerde}>Continuar no Drux</Link>}
      </div>
    </MolduraEntrada>
  )
}

/** Avisos no alto de todas as telas, até a pessoa resolver. */
export function AvisosDaConta({ email, faltaConfirmar, faltaAceitar }: { email: string; faltaConfirmar: boolean; faltaAceitar: boolean }) {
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
        ? <Aviso tipo="ok">Enviamos um novo link para <b className="break-all">{email}</b>. Ele vale por 48 horas. Se não chegar, confira a caixa de spam.</Aviso>
        : <Aviso tipo="atencao">
            <p>Confirme o seu e-mail pelo link que enviamos para <b className="break-all">{email}</b>. Isso libera o envio do certificado digital e a conexão com o banco, e garante que você consiga recuperar a senha.</p>
            <Botao tipo="secundario" className="mt-3" carregando={carregando} onClick={() => executar(() => api.post('/conta/confirmar-email'), () => setEnviado(true))}>Enviar o link</Botao>
          </Aviso>)}
      <Erros lista={erros} />
    </div>
  )
}
