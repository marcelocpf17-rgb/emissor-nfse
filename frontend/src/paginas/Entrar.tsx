import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ErroApi, sessao } from '../api'
import { Botao, Campo, Cartao, Erros } from '../ui'

export default function Entrar() {
  const nav = useNavigate()
  const [modo, setModo] = useState<'entrar' | 'cadastro'>('entrar')
  const [f, setF] = useState({ nome: '', email: '', senha: '' })
  const [erros, setErros] = useState<string[]>([])
  const [carregando, setCarregando] = useState(false)

  async function enviar(e: React.FormEvent) {
    e.preventDefault()
    setErros([])
    setCarregando(true)
    try {
      const r = await api.post(modo === 'entrar' ? '/auth/entrar' : '/auth/cadastro', f)
      sessao.salvar(r.token)
      nav(modo === 'cadastro' ? '/empresa' : '/')
      window.location.reload()
    } catch (ex) {
      setErros(ex instanceof ErroApi ? ex.mensagens : ['Erro inesperado.'])
    } finally {
      setCarregando(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 text-center">
          <div className="text-2xl font-bold text-emerald-700">Emissor NFS-e</div>
          <p className="text-sm text-slate-500">Notas fiscais de serviço direto no Portal Nacional, em menos de um minuto.</p>
        </div>
        <Cartao>
          <form onSubmit={enviar} className="space-y-4">
            {modo === 'cadastro' && (
              <Campo rotulo="Seu nome" required value={f.nome} onChange={(e) => setF({ ...f, nome: e.target.value })} />
            )}
            <Campo rotulo="E-mail" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
            <Campo rotulo="Senha" type="password" required minLength={modo === 'cadastro' ? 8 : undefined}
              ajuda={modo === 'cadastro' ? 'Pelo menos 8 caracteres.' : undefined}
              value={f.senha} onChange={(e) => setF({ ...f, senha: e.target.value })} />
            <Erros lista={erros} />
            <Botao className="w-full" carregando={carregando}>{modo === 'entrar' ? 'Entrar' : 'Criar conta'}</Botao>
          </form>
        </Cartao>
        <p className="mt-4 text-center text-sm text-slate-600">
          {modo === 'entrar' ? 'Ainda não tem conta? ' : 'Já tem conta? '}
          <button className="font-medium text-emerald-700 underline" onClick={() => { setModo(modo === 'entrar' ? 'cadastro' : 'entrar'); setErros([]) }}>
            {modo === 'entrar' ? 'Criar conta' : 'Entrar'}
          </button>
        </p>
      </div>
    </div>
  )
}
