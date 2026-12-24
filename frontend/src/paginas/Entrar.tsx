import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ErroApi, sessao } from '../api'
import { Check } from 'lucide-react'
import { Botao, Campo, Erros, Logo } from '../ui'

export default function Entrar() {
  const nav = useNavigate()
  const [modo, setModo] = useState<'entrar' | 'cadastro'>('entrar')
  const [f, setF] = useState({ nome: '', email: '', senha: '' })
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)
  // a senha já foi aceita e falta o código do aplicativo autenticador
  const [desafio, setDesafio] = useState('')
  const [codigo, setCodigo] = useState('')

  function entrou(token: string) {
    sessao.salvar(token)
    nav(modo === 'cadastro' ? '/empresa' : '/')
    window.location.reload()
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
      const r = await api.post(modo === 'entrar' ? '/auth/entrar' : '/auth/cadastro', f)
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
          ) : (<>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900">{modo === 'entrar' ? 'Entrar no Drux' : 'Criar sua conta'}</h2>
          <p className="mb-6 mt-1 text-sm text-slate-500">{modo === 'entrar' ? 'Que bom ter você de volta.' : 'Leva menos de um minuto.'}</p>
          <form onSubmit={enviar} className="space-y-4">
            {modo === 'cadastro' && (
              <Campo rotulo="Seu nome" required value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} />
            )}
            <Campo rotulo="E-mail" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
            <Campo rotulo="Senha" type="password" required minLength={modo === 'cadastro' ? 8 : undefined}
              ajuda={modo === 'cadastro' ? 'Pelo menos 8 caracteres.' : undefined}
              value={f.senha} onChange={(e) => setF({ ...f, senha: e.target.value })} />
            <Erros lista={erros} />
            <Botao className="h-11 w-full" carregando={carregando}>{modo === 'entrar' ? 'Entrar' : 'Criar conta'}</Botao>
          </form>
          <p className="mt-6 text-center text-sm text-slate-600">
            {modo === 'entrar' ? 'Ainda não tem conta? ' : 'Já tem conta? '}
            <button className="font-semibold text-emerald-700 hover:underline" onClick={() => { setModo(modo === 'entrar' ? 'cadastro' : 'entrar'); setErros([]) }}>
              {modo === 'entrar' ? 'Criar conta' : 'Entrar'}
            </button>
          </p>
          </>)}
        </div>
      </div>
    </div>
  )
}
