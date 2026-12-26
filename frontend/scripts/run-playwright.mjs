import { spawn } from 'node:child_process'
import { once } from 'node:events'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const baseUrl = 'http://127.0.0.1:4173/'
const viteCli = path.join(root, 'node_modules', 'vite', 'bin', 'vite.js')
const playwrightCli = path.join(root, 'node_modules', '@playwright', 'test', 'cli.js')

function start(command, args, env = process.env) {
  return spawn(process.execPath, [command, ...args], { cwd: root, env, stdio: 'inherit', windowsHide: true })
}

async function waitForServer(server) {
  const deadline = Date.now() + 15_000
  while (Date.now() < deadline) {
    if (server.exitCode !== null) throw new Error(`Vite exited before becoming ready (code ${server.exitCode}).`)
    try {
      const response = await fetch(baseUrl, { signal: AbortSignal.timeout(500) })
      if (response.ok) return
    } catch {
      await new Promise((resolve) => setTimeout(resolve, 250))
    }
  }
  throw new Error('Vite did not become ready on 127.0.0.1:4173.')
}

async function stop(server) {
  if (server.exitCode !== null || server.signalCode !== null) return
  server.kill('SIGTERM')
  const exited = await Promise.race([
    once(server, 'exit').then(() => true),
    new Promise((resolve) => setTimeout(() => resolve(false), 5_000)),
  ])
  if (!exited && server.exitCode === null && server.signalCode === null) server.kill('SIGKILL')
}

const vite = start(viteCli, ['--host', '127.0.0.1', '--port', '4173'], process.env)
let testExit = 1
try {
  await waitForServer(vite)
  const env = { ...process.env, SMARTCAMPUS_EXTERNAL_VITE: '1' }
  const runner = start(playwrightCli, ['test', ...process.argv.slice(2)], env)
  const [code, signal] = await once(runner, 'exit')
  testExit = code ?? (signal ? 1 : 0)
} catch (error) {
  process.stderr.write(`${error instanceof Error ? error.message : String(error)}\n`)
} finally {
  await stop(vite)
}

process.exitCode = testExit
