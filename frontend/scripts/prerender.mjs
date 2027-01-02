// Last build step: writes the landing page's HTML into dist/index.html and
// inlines the built stylesheet so first paint needs zero extra CSS round-trips.
import { readFileSync, writeFileSync } from 'node:fs'
import { renderLanding } from '../node_modules/.tmp/prerender/prerender.js'

const distDir = new URL('../dist/', import.meta.url)
const file = new URL('index.html', distDir)
const shell = readFileSync(file, 'utf8')
const landing = renderLanding()
if (!shell.includes('<!--landing-->') || !landing.includes('<h1')) {
  throw new Error('Could not prerender the landing page into dist/index.html')
}

let html = shell.replace('<!--landing-->', () => landing)

const cssLinkRe = /<link\s+rel="stylesheet"[^>]*href="(\/assets\/[^"]+\.css)"[^>]*>/
const match = html.match(cssLinkRe)
if (match) {
  const cssPath = new URL(match[1].replace(/^\//, ''), distDir)
  const css = readFileSync(cssPath, 'utf8')
  html = html.replace(cssLinkRe, () => `<style>${css}</style>`)
  console.log(`Inlined stylesheet ${match[1]} (${css.length} characters)`)
}

writeFileSync(file, html)
console.log(`Prerendered the landing page (${landing.length} characters)`)
