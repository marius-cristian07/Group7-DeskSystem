import { defineConfig, loadEnv } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), 'VITE_');
  const proxy = { '/api': { target: env.VITE_API_BASE_URL || 'http://127.0.0.1:8080' } };
  return { plugins: [react()], server: { proxy }, preview: { proxy } };
});
