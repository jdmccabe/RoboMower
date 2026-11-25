import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './base.css'
import App from './RoboApp.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)

if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    void navigator.serviceWorker.register('/sw.js').catch(() => {
      console.info('Offline notice is unavailable; the app can still run online.')
    })
  })
}
