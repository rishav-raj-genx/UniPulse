import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { ApiClient, resolveApiOrigin } from './api';
import { AuthProvider } from './auth';
import { StatusPanel } from './components/StatusPanel';
import './styles.css';

const root = document.getElementById('root');
if (!root) throw new Error('Application root is missing.');
try {
  const api = new ApiClient(resolveApiOrigin(import.meta.env.VITE_API_BASE_URL, import.meta.env.PROD));
  createRoot(root).render(<StrictMode><AuthProvider api={api}><App /></AuthProvider></StrictMode>);
} catch {
  createRoot(root).render(<main className="page-shell"><StatusPanel kind="error" title="The API connection is not configured.">Contact the campus operator to configure a secure API origin.</StatusPanel></main>);
}
