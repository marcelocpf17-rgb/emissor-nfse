import { useEffect, useState } from 'react'
import { NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, sessao } from './api'
import Clientes from './paginas/Clientes'
import Emitir from './paginas/Emitir'
import Empresa from './paginas/Empresa'
import Entrar from './paginas/Entrar'
import Notas from './paginas/Notas'
import Painel from './paginas/Painel'
import Servicos from './paginas/Servicos'

const MENU = [
  ['/', 'Início', '🏠'],
  ['/emitir', 'Emitir nota', '➕'],
  ['/notas', 'Minhas notas', '📄'],
  ['/clientes', 'Clientes', '👥'],
  ['/servicos', 'Serviços', '🧰'],
  ['/empresa', 'Minha empresa', '🏢'],
] as const

function Layout({ children }: { children: React.ReactNode }) {
  const nav = useNavigate()
  const [nome, setNome] = useState('')
  const [menuAberto, setMenuAberto] = useState(false)
  const local = useLocation()
  useEffect(() => setMenuAberto(false), [local.pathname])
  useEffect(() => {
    api.get('/eu').then((u) => {
      setNome(u.nome)
      if (!u.tem_empresa && local.pathname !== '/empresa') nav('/empresa')
    }).catch(() => {})
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="min-h-screen md:flex">
      <header className="flex items-center justify-between border-b bg-white px-4 py-3 md:hidden">
        <span className="font-semibold text-emerald-700">Emissor NFS-e</span>
        <button onClick={() => setMenuAberto(!menuAberto)} className="text-2xl" aria-label="Menu">☰</button>
      </header>
      <aside className={`${menuAberto ? 'block' : 'hidden'} w-full border-r bg-white md:block md:min-h-screen md:w-60`}>
        <div className="hidden px-5 py-5 md:block">
          <div className="text-lg font-bold text-emerald-700">Emissor NFS-e</div>
          <div className="text-xs text-slate-500">Portal Nacional</div>
        </div>
        <nav className="flex flex-col gap-1 px-3 pb-4">
          {MENU.map(([to, texto, icone]) => (
            <NavLink key={to} to={to} end={to === '/'}
              className={({ isActive }) => `flex items-center gap-3 rounded-lg px-3 py-2 text-sm ${isActive ? 'bg-emerald-50 font-medium text-emerald-800' : 'text-slate-600 hover:bg-slate-50'}`}>
              <span>{icone}</span>{texto}
            </NavLink>
          ))}
          <div className="mt-6 border-t px-3 pt-4 text-xs text-slate-500">
            {nome && <div className="mb-2">Olá, {nome}</div>}
            <button className="text-slate-600 underline" onClick={() => { sessao.sair(); nav('/entrar') }}>Sair</button>
          </div>
        </nav>
      </aside>
      <main className="mx-auto w-full max-w-5xl flex-1 p-4 md:p-8">{children}</main>
    </div>
  )
}

export default function App() {
  const logado = !!sessao.token()
  return (
    <Routes>
      <Route path="/entrar" element={<Entrar />} />
      <Route path="*" element={logado ? (
        <Layout>
          <Routes>
            <Route path="/" element={<Painel />} />
            <Route path="/emitir" element={<Emitir />} />
            <Route path="/notas" element={<Notas />} />
            <Route path="/clientes" element={<Clientes />} />
            <Route path="/servicos" element={<Servicos />} />
            <Route path="/empresa" element={<Empresa />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </Layout>
      ) : <Navigate to="/entrar" />} />
    </Routes>
  )
}
