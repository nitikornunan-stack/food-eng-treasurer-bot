import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  base: '/food-eng-treasurer-bot/',
  server: {
    port: 5173,
  },
})
