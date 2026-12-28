import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, ErroApi, sessao } from '../api'
import { conviteGuardado } from '../convite'
import { Check } from 'lucide-react'
import { Aviso, Botao, Campo, Erros, Logo } from '../ui'
import { CONTATO } from './Legal'

/** Fundo da entrada, com a apresentação do Drux ao lado. Também usado nas telas abertas pelos links do e-mail. */
export function MolduraEntrada({ children }: { children: React.ReactNode }) {
  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-tinta p-12 lg:flex lg:flex-col">
        <div className="pointer-events-none absolute -right-32 -top-32 h-96 w-96 rounded-full bg-emerald-500/20 blur-3xl" />
        <div className="pointer-events-none absolute -bottom-40 -left-20 h-96 w-96 rounded-full bg-sky-500/10 blur-3xl" />
        <Logo claro />
        <div className="relative mt-auto max-w-md">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight text-white">Sua nota fiscal de serviço, direto no Portal Nacional.</h1>
          <p className="mt-4 text-slate-400">Emita, acompanhe, corrija e envie ao contador em poucos cliques, com o leiaute oficial da NFS-e Nacional.</p>
          <ul className="mt-8 space-y-3 text-sm text-slate-300">
            {['Comunicação direta com a Sefin Nacional', 'Certificado A1 guardado com criptografia', 'PDF (DANFSe) e XML de cada nota'].map((t) => (
              <li key={t} className="flex items-center gap-3"><span className="flex h-6 w-6 items-center justify-center rounded-full bg-emerald-500/15 text-emerald-400"><Check className="h-3.5 w-3.5" strokeWidth={3} /></span>{t}</li>
            ))}
          </ul>
        </div>
      </div>
      <div className="flex items-center justify-center p-6">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden"><Logo /></div>
          {children}
          <p className="mt-10 text-center text-xs text-slate-500">
            <Link className="hover:underline" to="/termos">Termos de Uso</Link> · <Link className="hover:underline" to="/privacidade">Política de Privacidade</Link> · <a className="hover:underline" href={`mailto:${CONTATO}`}>Ajuda</a>
          </p>
        </div>
      </div>
    </div>
  )
}

export default function Entrar() {
  const nav = useNavigate()
  const [params] = useSearchParams()
  const [convite] = useState(conviteGuardado)      // contador que veio do link do convite: volta para ele depois de entrar
  const [modo, setModo] = useState<'entrar' | 'cadastro' | 'esqueci'>(params.has('esqueci') ? 'esqueci' : params.has('cadastro') ? 'cadastro' : 'entrar')
  const [f, setF] = useState({ nome: '', email: convite?.email ?? '', senha: '' })
  const [aceite, setAceite] = useState(false)
  const [linkEnviado, setLinkEnviado] = useState(false)
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  // a senha já foi aceita e falta o código do aplicativo autenticador
  const [desafio, setDesafio] = useState('')
  const [codigo, setCodigo] = useState('')

  function entrou(token: string) {
    sessao.salvar(token)
    nav(convite ? '/convite' : modo === 'cadastro' ? '/empresa' : '/')
    window.location.reload()
  }

  function mudar(m: typeof modo) {
    setModo(m); setErros([]); setLinkEnviado(false)
  }

  async function pedirLink(e: React.FormEvent) {
    e.preventDefault()
    setErros([])
    setCarregando(true)
    try {
      await api.post('/auth/esqueci-senha', { email: f.email })
      setLinkEnviado(true)
    } catch (ex) {
      setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.'])
    } finally {
      setCarregando(false)
    }
  }

  async function enviarCodigo(e: React.FormEvent) {
    e.preventDefault()
    setErros([])
    setCarregando(true)
    try {
      entrou((await api.post('/auth/segunda-etapa', { desafio, codigo })).token)
    } catch (ex) {
      setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.'])
      setCodigo('')
      if (ex instanceof ErroApi && ex.status === 401) setDesafio('')
    } finally {
      setCarregando(false)
    }
  }

  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    setErros([])
    setCarregando(true)
    try {
      const r = await api.post(modo === 'entrar' ? '/auth/entrar' : '/auth/cadastro', modo === 'entrar' ? f : { ...f, aceite_termos: aceite })
      if (r.segunda_etapa) {
        setDesafio(r.desafio)
        setF({ ...f, senha: '' })
      } else entrou(r.token)
    } catch (ex) {
      setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.'])
    } finally {
      setCarregando(false)
    }
  }

  return (
    <MolduraEntrada>
          {desafio ? (
            <form onSubmit={enviarCodigo} className="space-y-4">
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Confirme que é você</h2>
              <p className="text-sm text-slate-500">Abra o aplicativo autenticador no celular e digite o código de 6 números do Drux. Sem o celular, use um dos seus códigos de reserva.</p>
              <Campo rotulo="Código" required autoFocus autoComplete="one-time-code" value={codigo} onChange={(e) => setCodigo(e.target.value)} />
              <Erros lista={erros} />
              <Botao className="h-11 w-full" carregando={carregando}>Confirmar</Botao>
              <button type="button" className="w-full text-center text-sm font-semibold text-emerald-700 hover:underline"
                onClick={() => { setDesafio(''); setCodigo(''); setErros([]) }}>Voltar</button>
            </form>
          ) : modo === 'esqueci' ? (
            <form onSubmit={pedirLink} className="space-y-4">
              <h2 className="text-2xl font-semibold tracking-tight text-slate-900">Esqueci minha senha</h2>
              {linkEnviado ? (
                <Aviso tipo="ok">Se houver uma conta com o e-mail <b className="break-all">{f.email}</b>, o link para criar a nova senha chega em alguns minutos e vale por 1 hora. Se não chegar, confira a caixa de spam.</Aviso>
              ) : (<>
                <p className="text-sm text-slate-500">Digite o e-mail da sua conta. Vamos enviar um link para você criar uma nova senha.</p>
                <Campo rotulo="E-mail" type="email" required autoFocus autoComplete="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
                <Erros lista={erros} />
                <Botao className="h-11 w-full" carregando={carregando}>Enviar link</Botao>
              </>)}
              <button type="button" className="w-full text-center text-sm font-semibold text-emerald-700 hover:underline" onClick={() => mudar('entrar')}>Voltar para a entrada</button>
            </form>
          ) : (<>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">{modo === 'entrar' ? 'Entrar no Drux' : 'Criar sua conta'}</h2>
          <p className="mb-6 mt-1 text-sm text-slate-500">{modo === 'entrar' ? 'Que bom ter você de volta.' : 'Leva menos de um minuto.'}</p>
          {convite && <div className="mb-4"><Aviso>Use o e-mail do convite, <b className="break-all">{convite.email}</b>. Depois você volta para aceitar.</Aviso></div>}
          <form onSubmit={enviar} className="space-y-4">
            {modo === 'cadastro' && (
              <Campo rotulo="Seu nome" required value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} />
            )}
            <Campo rotulo="E-mail" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
            <Campo rotulo="Senha" type="password" required minLength={modo === 'cadastro' ? 8 : undefined}
              ajuda={modo === 'cadastro' ? 'Pelo menos 8 caracteres.' : undefined}
              value={f.senha} onChange={(e) => setF({ ...f, senha: e.target.value })} />
            {modo === 'entrar' ? (
              <p className="text-right"><button type="button" className="text-sm font-semibold text-emerald-700 hover:underline" onClick={() => mudar('esqueci')}>Esqueci minha senha</button></p>
            ) : (
              <label className="flex cursor-pointer items-start gap-2.5 text-sm text-slate-600">
                <input type="checkbox" required className="mt-1 shrink-0" checked={aceite} onChange={(e) => setAceite(e.target.checked)} />
                <span>Li e aceito os <Link className="font-semibold text-emerald-700 underline" to="/termos" target="_blank">Termos de Uso</Link> e li a <Link className="font-semibold text-emerald-700 underline" to="/privacidade" target="_blank">Política de Privacidade</Link>.</span>
              </label>
            )}
            <Erros lista={erros} />
            <Botao className="h-11 w-full" carregando={carregando}>{modo === 'entrar' ? 'Entrar' : 'Criar conta'}</Botao>
          </form>
          <p className="mt-6 text-center text-sm text-slate-600">
            {modo === 'entrar' ? 'Ainda não tem conta? ' : 'Já tem conta? '}
            <button className="font-semibold text-emerald-700 hover:underline" onClick={() => mudar(modo === 'entrar' ? 'cadastro' : 'entrar')}>
              {modo === 'entrar' ? 'Criar conta' : 'Entrar'}
            </button>
          </p>
          </>)}
    </MolduraEntrada>
  )
}
