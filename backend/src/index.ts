import { createApp } from './app'
import { sweepInflightMessages } from './modules/chat'
import { createBackendRuntime } from './runtime'

const runtime = createBackendRuntime()

// Zombie sweep: the in-memory job registry does not survive a restart, so mark
// any orphaned in-flight message failed instead of leaving it "streaming" forever.
// Non-fatal: a startup DB hiccup must not stop the server from booting.
try {
  const swept = await sweepInflightMessages(runtime.prisma)
  if (swept > 0) console.log(`Swept ${swept} orphaned in-flight message(s) to failed`)
} catch (error) {
  console.error('Startup in-flight sweep failed (continuing):', error)
}

const app = createApp({ env: runtime.env, prisma: runtime.prisma })

const server = Bun.serve({
  port: runtime.env.PORT,
  fetch: app.fetch,
  // Сборка презентации — минуты: модель планирует, композитор раскладывает, движок
  // рисует. Значение Bun по умолчанию (10 секунд) рвало ровно этот запрос, и в чате
  // появлялось «Не удалось отправить сообщение» при живой, идущей своим ходом работе.
  // 255 — потолок, который принимает Bun; это предел ожидания, а не задержка.
  idleTimeout: 255,
})

console.log(`Backend listening on ${server.url}`)

let shuttingDown = false

async function shutdown(signal: string) {
  if (shuttingDown) return
  shuttingDown = true

  console.log(`Backend received ${signal}; shutting down`)
  await server.stop(true)
  await runtime.close()
}

process.on('SIGINT', () => {
  void shutdown('SIGINT')
})

process.on('SIGTERM', () => {
  void shutdown('SIGTERM')
})
