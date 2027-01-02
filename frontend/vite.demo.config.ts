import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig, type Plugin } from 'vite'

/** Mete el código y los estilos dentro de la página: un archivo que se abre con doble clic, sin servidor ni internet. */
const singleFile: Plugin = {
  name: 'single-file',
  enforce: 'post',
  generateBundle(_, bundle) {
    const files = Object.values(bundle)
    const page = files.find((file) => file.fileName.endsWith('.html'))
    const code = files.filter((file) => file.type === 'chunk')
    const styles = files.filter((file) => file.fileName.endsWith('.css'))
    if (page?.type !== 'asset' || code.length !== 1 || styles.length !== 1 || styles[0].type !== 'asset') {
      this.error('La demo tiene que quedar en una página, un script y una hoja de estilos.')
    }
    // Un archivo abierto del disco no puede cargar módulos: el script va al final, como uno clásico
    const html = String(page.source)
      .replace(/\s*<script type="module".*?<\/script>|\s*<link rel="stylesheet".*?>/g, '')
      .replace('</head>', () => `<style>${String(styles[0].type === 'asset' && styles[0].source)}</style></head>`)
      .replace('</body>', () => `<script>${code[0].code.replace(/<\/script/gi, '<\\/script')}</script></body>`)
    for (const file of files) delete bundle[file.fileName]
    this.emitFile({ type: 'asset', fileName: 'demo-investment-tracker.html', source: html })
  },
}

export default defineConfig({
  plugins: [react(), tailwindcss(), singleFile],
  build: {
    outDir: 'dist-demo',
    copyPublicDir: false,
    modulePreload: false,
    cssCodeSplit: false, // si no, los estilos van dentro del script y la página parpadea al abrirse
    chunkSizeWarningLimit: 2000,
    rolldownOptions: { input: 'demo/index.html', output: { format: 'iife', codeSplitting: false } },
  },
})
