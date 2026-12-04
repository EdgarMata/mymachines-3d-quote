import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
const App = lazy(() => import('./App'))
const Admin = lazy(() => import('./admin/Admin'))

const isAdmin = /^\/admin(?:\/|$)/.test(window.location.pathname)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={null}>
      {isAdmin ? <Admin /> : <App />}
    </Suspense>
  </StrictMode>,
)
