import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter } from 'react-router-dom'
import './index.css'
import App from './App'
import { BalaoConfirmacao } from './confirmar'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <BrowserRouter>
      <App />
      <BalaoConfirmacao />
    </BrowserRouter>
  </StrictMode>,
)
