import { readdir, stat } from 'node:fs/promises'
import { resolve } from 'node:path'

const assetsDir = resolve('dist/assets')
const budgetBytes = 850 * 1024
const files = (await readdir(assetsDir)).filter(name => name.endsWith('.js'))
const chunks = await Promise.all(files.map(async name => ({
  name,
  bytes: (await stat(resolve(assetsDir, name))).size,
})))
const oversized = chunks.filter(chunk => chunk.bytes > budgetBytes)

if (oversized.length > 0) {
  const details = oversized
    .map(chunk => `${chunk.name}: ${(chunk.bytes / 1024).toFixed(2)} kB`)
    .join('\n')
  throw new Error(`前端 JavaScript 分包超过 850 kB 预算：\n${details}`)
}

console.log('[OK] bundle budget')
