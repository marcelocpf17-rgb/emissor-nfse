import { useEffect, useState } from 'react'
import { Building2, Briefcase, FilePlus2, FileText, FlaskConical, LayoutDashboard, LockKeyhole, LogOut, Menu, Package, Plus, ShieldCheck, ShoppingBag, Users, Wallet, X } from 'lucide-react'
import { Link, NavLink, Navigate, Route, Routes, useLocation, useNavigate } from 'react-router-dom'
import { api, definirEmpresa, sessao } from './api'
import { TrocaEmpresa } from './empresas'
import { ContextoModulos, ForaDoPlano, TUDO, useModulos, type Modulos } from './modulos'
import { Aviso, Logo } from './ui'
import Clientes from './paginas/Clientes'
import Convite from './paginas/Convite'
import { AvisosDaConta, ConfirmarEmail, NovaSenha } from './paginas/Conta'
import Emitir from './paginas/Emitir'
import Empresa from './paginas/Empresa'
import Entrar from './paginas/Entrar'
import Financeiro from './paginas/Financeiro'
import ImportarPedidos from './paginas/ImportarPedidos'
import { CONTATO, Privacidade, Termos } from './paginas/Legal'
import Notas from './paginas/Notas'
import Painel from './paginas/Painel'
import PdfNota from './paginas/PdfNota'
import Planos from './paginas/Planos'
import Seguranca from './paginas/Seguranca'
import Servicos from './paginas/Servicos'
import Vendas from './paginas/Vendas'

const MENU = [
  ['/', 'Início', LayoutDashboard],
  ['/emitir', 'Emitir nota', FilePlus2],
  ['/notas', 'Minhas notas', FileText],
  ['/vendas', 'Vendas', ShoppingBag],
  ['/financeiro', 'Financeiro', Wallet],
  ['/clientes', 'Clientes', Users],
  ['/servicos', 'Serviços', Briefcase],
  ['/empresa', 'Minha empresa', Building2],
  ['/seguranca', 'Segurança', LockKeyhole],
  ['/planos', 'Planos dos clientes', Package],
] as const

function noMenu(caminho: string, m: Modulos) {
  switch (caminho) {
    case '/emitir': return m.notas && !m.consulta
    case '/notas': return m.notas || m.temNotas      // as já emitidas continuam acessíveis
    case '/vendas': case '/financeiro': return m.financeiro
    case '/planos': return m.administrador
    default: return true
  }
}

function iniciais(nome: string) {
  return nome.split(/\s+/).filter(Boolean).slice(0, 2).map((p) => p[0]!.toUpperCase()).join('') || '?'
}

function Layout({ children }: { children: React.ReactNode }) {
  const nav = useNavigate()
  const [nome, setNome] = useState('')
  const [modulos, setModulos] = useState<Modulos | null>(null)
  const [empresa, setEmpresa] = useState<{ nome: string; ambiente: string } | null>(null)
  const [conta, setConta] = useState<{ email: string; faltaConfirmar: boolean; linkEnviado: boolean; faltaAceitar: boolean } | null>(null)
  const [menuAberto, setMenuAberto] = useState(false)
  const local = useLocation()
  useEffect(() => setMenuAberto(false), [local.pathname])
  useEffect(() => {
    api.get('/eu').then((u) => {
      setNome(u.nome)
      definirEmpresa(u.empresa_id)
      setConta({ email: u.email, faltaConfirmar: u.falta_confirmar_email, linkEnviado: u.confirmacao_enviada, faltaAceitar: u.falta_aceitar_termos })
      setModulos({ plano: u.plano, notas: u.modulos.includes('notas'), financeiro: u.modulos.includes('financeiro'), temNotas: u.tem_notas, administrador: u.administrador, consulta: u.perfil === 'contador' })
      if (!u.tem_empresa && local.pathname !== '/empresa') nav('/empresa')
    }).catch(() => setModulos(TUDO))      // sem a resposta, o servidor é que barra
    const lerEmpresa = () => { api.get('/painel').then((p) => setEmpresa({ nome: p.empresa, ambiente: p.ambiente })).catch(() => {}) }
    lerEmpresa()
    window.addEventListener('ambiente-trocado', lerEmpresa)   // o selo do topo acompanha a troca feita em Minha empresa
    return () => window.removeEventListener('ambiente-trocado', lerEmpresa)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  const menu = MENU.filter(([to]) => modulos && noMenu(to, modulos))
  const soFinanceiro = !!modulos && !modulos.notas
  const principal = soFinanceiro ? '/vendas?nova=1' : '/emitir'
  const abas: [string, string, typeof FileText][] = soFinanceiro
    ? [['/', 'Início', LayoutDashboard], ['/vendas', 'Vendas', ShoppingBag], ['/financeiro', 'Financeiro', Wallet], ['/clientes', 'Clientes', Users]]
    : [['/', 'Início', LayoutDashboard], ['/notas', 'Notas', FileText], ['/clientes', 'Clientes', Users], ['/servicos', 'Serviços', Briefcase]]
  const consulta = !!modulos?.consulta
  const testes = empresa?.ambiente === 'restrita'
  const sair = () => { sessao.sair(); nav('/entrar') }

  const itemMenu = (to: string, texto: string, Icone: typeof FileText) => (
    <NavLink key={to} to={to} end={to === '/'}
      className={({ isActive }) => `group flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${isActive
        ? 'bg-white/10 text-white shadow-[inset_0_0_0_1px_rgba(255,255,255,0.06)]'
        : 'text-slate-400 hover:bg-white/5 hover:text-slate-100'}`}>
      {({ isActive }) => (<>
        <Icone className={`h-[18px] w-[18px] ${isActive ? 'text-emerald-400' : 'text-slate-500 group-hover:text-slate-300'}`} strokeWidth={2} />
        {texto}
      </>)}
    </NavLink>
  )

  return (
    <div className="min-h-screen md:flex">
      {/* Menu lateral (computador) */}
      <aside className="hidden md:sticky md:top-0 md:flex md:h-screen md:w-64 md:shrink-0 md:flex-col md:bg-tinta md:px-4 md:py-6">
        <div className="px-2"><Logo claro /></div>
        {!consulta && <Link to={principal} className="mt-8 flex h-11 items-center justify-center gap-2 rounded-xl bg-emerald-500 text-sm font-semibold text-white shadow-lg shadow-emerald-500/20 transition hover:bg-emerald-400">
          <Plus className="h-4 w-4" strokeWidth={2.5} /> {soFinanceiro ? 'Nova venda' : 'Nova nota'}
        </Link>}
        <nav className="mt-6 flex flex-col gap-1">
          <div className="mb-1 px-3 text-[0.68rem] font-semibold uppercase tracking-wider text-slate-500">Menu</div>
          {menu.filter(([to]) => to !== '/emitir').map(([to, texto, Icone]) => itemMenu(to, texto, Icone))}
        </nav>
        <div className="mt-auto rounded-2xl bg-white/5 p-3 ring-1 ring-white/5">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-emerald-500/15 text-xs font-semibold text-emerald-300">{iniciais(nome)}</span>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-medium text-white">{nome || '…'}</div>
              <div className="truncate text-xs text-slate-400">{empresa?.nome ?? ''}</div>
            </div>
            <button onClick={sair} title="Sair" aria-label="Sair" className="rounded-lg p-1.5 text-slate-400 transition hover:bg-white/10 hover:text-white">
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        {/* Barra superior */}
        <header className="sticky top-0 z-30 border-b border-slate-200/70 bg-white/80 backdrop-blur-md">
          <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-3 px-4 md:px-8">
            <div className="md:hidden"><Logo compacto /></div>
            <TrocaEmpresa nome={empresa?.nome ?? ''} />
            <div className="flex shrink-0 items-center gap-2">
              {empresa && modulos && !soFinanceiro && (testes
                ? <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-3 py-1 text-xs font-medium text-amber-800 ring-1 ring-inset ring-amber-600/20" title="As notas emitidas aqui não têm validade jurídica">
                    <FlaskConical className="h-3.5 w-3.5" /> <span className="sm:hidden">Testes</span><span className="hidden sm:inline">Ambiente de testes</span>
                  </span>
                : <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-50 px-3 py-1 text-xs font-medium text-emerald-700 ring-1 ring-inset ring-emerald-600/20">
                    <ShieldCheck className="h-3.5 w-3.5" /> Produção
                  </span>)}
              <button onClick={() => setMenuAberto(!menuAberto)} className="flex h-10 w-10 items-center justify-center rounded-xl text-slate-600 hover:bg-slate-100 md:hidden" aria-label="Menu">
                {menuAberto ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
              </button>
            </div>
          </div>
          {/* Menu completo no celular */}
          {menuAberto && (
            <div className="border-t border-slate-200 bg-tinta px-4 pb-4 pt-3 md:hidden">
              <nav className="flex flex-col gap-1">{menu.map(([to, texto, Icone]) => itemMenu(to, texto, Icone))}</nav>
              <div className="mt-3 flex items-center justify-between border-t border-white/10 px-3 pt-3 text-sm text-slate-300">
                <span className="truncate">{nome}</span>
                <button onClick={sair} className="inline-flex items-center gap-1.5 text-slate-400 hover:text-white"><LogOut className="h-4 w-4" /> Sair</button>
              </div>
            </div>
          )}
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-28 pt-6 md:px-8 md:pb-12 md:pt-8">
          {conta && <AvisosDaConta {...conta} />}
          {consulta && (local.pathname === '/vendas' || local.pathname === '/financeiro') && <div className="mb-6"><Aviso>Seu acesso é de consulta. Só a empresa pode lançar ou mudar valores.</Aviso></div>}
          {modulos ? <ContextoModulos.Provider value={modulos}>{children}</ContextoModulos.Provider> : <p className="text-slate-500">Carregando…</p>}
          <footer className="mt-12 text-center text-xs text-slate-500">
            <Link className="hover:underline" to="/termos">Termos de Uso</Link> · <Link className="hover:underline" to="/privacidade">Política de Privacidade</Link> · <a className="hover:underline" href={`mailto:${CONTATO}?subject=${encodeURIComponent('Problema no Drux')}`}>Relatar um problema</a>
          </footer>
        </main>
      </div>

      {/* Barra inferior (celular) */}
      <nav className="fixed inset-x-0 bottom-0 z-40 border-t border-slate-200 bg-white/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden">
        <div className={`grid items-end px-2 ${consulta ? 'grid-cols-4' : 'grid-cols-5'}`}>
          {abas.slice(0, 2).map(([to, t, I]) => <AbaCelular key={to} to={to} texto={t} Icone={I} />)}
          {!consulta && <Link to={principal} className="-mt-5 flex flex-col items-center gap-1 pb-2 text-[0.68rem] font-medium text-emerald-700">
            <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-emerald-400 to-emerald-600 text-white shadow-lg shadow-emerald-600/30 ring-4 ring-white">
              <Plus className="h-6 w-6" strokeWidth={2.5} />
            </span>
            {soFinanceiro ? 'Vender' : 'Emitir'}
          </Link>}
          {abas.slice(2).map(([to, t, I]) => <AbaCelular key={to} to={to} texto={t} Icone={I} />)}
        </div>
      </nav>
    </div>
  )
}

function AbaCelular({ to, texto, Icone }: { to: string; texto: string; Icone: typeof FileText }) {
  return (
    <NavLink to={to} end={to === '/'} className={({ isActive }) => `flex flex-col items-center gap-1 py-2.5 text-[0.68rem] font-medium ${isActive ? 'text-emerald-700' : 'text-slate-500'}`}>
      <Icone className="h-5 w-5" />{texto}
    </NavLink>
  )
}

function Do({ modulo, children }: { modulo: 'notas' | 'financeiro'; children: React.ReactNode }) {
  return useModulos()[modulo] ? children : <ForaDoPlano modulo={modulo} />
}

function MinhasNotas() {
  const { notas, temNotas } = useModulos()
  return notas || temNotas ? <Notas /> : <ForaDoPlano modulo="notas" />
}

export default function App() {
  const logado = !!sessao.token()
  return (
    <Routes>
      <Route path="/entrar" element={<Entrar />} />
      <Route path="/nova-senha" element={<NovaSenha />} />
      <Route path="/confirmar-email" element={<ConfirmarEmail />} />
      <Route path="/convite" element={<Convite />} />
      <Route path="/termos" element={<Termos />} />
      <Route path="/privacidade" element={<Privacidade />} />
      <Route path="/notas/:id/pdf" element={logado ? <PdfNota /> : <Navigate to="/entrar" />} />
      <Route path="*" element={logado ? (
        <Layout>
          <Routes>
            <Route path="/" element={<Painel />} />
            <Route path="/emitir" element={<Do modulo="notas"><Emitir /></Do>} />
            <Route path="/notas" element={<MinhasNotas />} />
            <Route path="/vendas" element={<Do modulo="financeiro"><Vendas /></Do>} />
            <Route path="/vendas/importar" element={<Do modulo="financeiro"><ImportarPedidos /></Do>} />
            <Route path="/financeiro" element={<Do modulo="financeiro"><Financeiro /></Do>} />
            <Route path="/clientes" element={<Clientes />} />
            <Route path="/servicos" element={<Servicos />} />
            <Route path="/empresa" element={<Empresa />} />
            <Route path="/planos" element={<Planos />} />
            <Route path="/seguranca" element={<Seguranca />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </Layout>
      ) : <Navigate to="/entrar" />} />
    </Routes>
  )
}
