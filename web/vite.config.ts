import { existsSync, readdirSync, readFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import tailwind from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

const here = dirname(fileURLToPath(import.meta.url))

// the notices of everything which is part of the built files, their licenses ask for it
function licenses(): Plugin {
  return {
    name: 'licenses',
    generateBundle(_options, bundle) {
      // its base styles are in app.css
      const folders = new Set([join(here, 'node_modules', 'tailwindcss')])
      for (const chunk of Object.values(bundle)) {
        if (chunk.type !== 'chunk') continue
        for (const id of Object.keys(chunk.modules)) {
          const found = /^.*[\\/]node_modules[\\/](?:@[^\\/]+[\\/])?[^\\/]+/.exec(id.replace(/^\0/, ''))
          if (found) folders.add(found[0])
        }
      }
      const texts = [...folders].map(folder => {
        const about = JSON.parse(readFileSync(join(folder, 'package.json'), 'utf8')) as { name: string, version: string, license: string }
        const file = existsSync(folder) && readdirSync(folder).find(name => /^licen[cs]e/i.test(name))
        const text = file ? readFileSync(join(folder, file), 'utf8').replaceAll('\r\n', '\n').trim() : 'No license file in the package.'
        return `${about.name} ${about.version}\nLicense: ${about.license}\n\n${text}\n`
      })
      // not localeCompare, the order has to be the same on every computer
      this.emitFile({ type: 'asset', fileName: 'licenses.txt', source: texts.sort().join(`\n${'-'.repeat(78)}\n\n`) })
    },
  }
}

export default defineConfig({
  // DashManage serves the files below /next/
  base: './',
  plugins: [react(), tailwind(), licenses()],
  resolve: { alias: { 'react-style-singleton': join(here, 'src', 'style-singleton.ts') } },
  build: {
    outDir: join(here, '..', 'Nagstamon', 'resources', 'web', 'next'),
    emptyOutDir: true,
    // the policy of the page does not allow data: addresses
    assetsInlineLimit: 0,
    modulePreload: { polyfill: false },
    // fixed names, Nagstamon only serves files from a fixed list and tells browsers not to store them
    rolldownOptions: {
      output: { entryFileNames: 'app.js', assetFileNames: 'app[extname]', codeSplitting: false },
    },
  },
})
