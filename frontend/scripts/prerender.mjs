// Last build step: writes the landing page's HTML into dist/index.html.
import { readFileSync, writeFileSync } from 'node:fs'
import { renderLanding } from '../node_modules/.tmp/prerender/prerender.js'

const file = new URL('../dist/index.html', import.meta.url)
const shell = readFileSync(file, 'utf8')
const landing = renderLanding()
if (!shell.includes('<!--landing-->') || !landing.includes('<h1')) {
  throw new Error('Could not prerender the landing page into dist/index.html')
}
writeFileSync(file, shell.replace('<!--landing-->', () => landing))
console.log(`Prerendered the landing page (${landing.length} characters)`)
