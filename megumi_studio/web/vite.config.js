import {defineConfig} from 'vite'
import react from '@vitejs/plugin-react'
import tailwind from '@tailwindcss/vite'
export default defineConfig({
  plugins:[react(),tailwind(),{
    name:'authoring-boundary',
    generateBundle(){
      for(const id of this.getModuleIds()){
        if(/(?:^|[\\/])(?:inkjs[\\/]|ink-scenes\.mjs$)/.test(id))
          this.error('Ink is an offline authoring dependency only: '+id)
      }
    }
  }],
  server:{port:Number(process.env.MEGUMI_WEB_PORT || 5173),proxy:{'/api':process.env.MEGUMI_URL || 'http://127.0.0.1:8000'}}
})
