/**
 * Одна команда, поднимающая платформу целиком.
 *
 * Порядок важен и раньше жил в голове у человека: база и хранилище файлов -> миграции ->
 * сервис презентаций -> сервер -> сайт. Здесь он записан один раз, вместе с ожиданием
 * готовности каждого шага: следующий стартует, только когда предыдущий реально отвечает.
 *
 * Всё живёт в ОДНОМ окне. Закрыть — Ctrl+C, тогда процессы гасятся сами; контейнеры
 * остаются (они лёгкие), их снимает `bun run stop`.
 */
import { spawn } from 'node:child_process'

import {
  BROWSER_URL, CHECK_FAIL, PORTS, collectChecks, containerOnPort, deckPython, isWindows,
  printCheck, projectContainers, repositoryRoot, run, waitForHttp, waitForPort,
} from './local-stack.mjs'

const children = []
let shuttingDown = false

function step(message) {
  console.log(`\n▸ ${message}`)
}

function fail(message, detail) {
  console.log(`\n✗ ${message}`)
  if (detail) for (const line of String(detail).split('\n')) console.log(`  ${line}`)
  console.log('\nПлатформа не запущена. Проверьте готовность: bun run doctor')
  stopChildren()
  process.exit(1)
}

/** Фоновый процесс с префиксом в выводе, чтобы было видно, кто что говорит. */
function background(label, command, args, options = {}) {
  const child = spawn(command, args, {
    cwd: options.cwd ?? repositoryRoot,
    env: { ...process.env, ...options.env },
    shell: isWindows,
    windowsHide: true,
  })
  const pipe = (stream) => {
    stream?.setEncoding('utf8')
    let tail = ''
    stream?.on('data', (chunk) => {
      const lines = (tail + chunk).split(/\r?\n/)
      tail = lines.pop() ?? ''
      for (const line of lines) if (line.trim()) console.log(`  ${label} │ ${line}`)
    })
  }
  pipe(child.stdout)
  pipe(child.stderr)
  child.on('close', (code) => {
    if (shuttingDown) return
    fail(`${label} неожиданно остановился (код ${code}).`,
      'Посмотрите его сообщения выше — там причина.')
  })
  children.push(child)
  return child
}

function stopChildren() {
  shuttingDown = true
  for (const child of children) {
    if (child.exitCode !== null || child.killed) continue
    try {
      if (isWindows) spawn('taskkill', ['/pid', String(child.pid), '/t', '/f'], { windowsHide: true })
      else child.kill('SIGTERM')
    } catch { /* процесс уже мёртв — это нормально */ }
  }
}

for (const signal of ['SIGINT', 'SIGTERM']) {
  process.on(signal, () => {
    console.log('\n\nОстанавливаю платформу…')
    stopChildren()
    console.log('Готово. Базу и хранилище можно погасить командой: bun run stop')
    process.exit(0)
  })
}

// ---------------------------------------------------------------- 0. готовность

step('Проверяю, всё ли на месте')
const checks = await collectChecks()
const blockers = checks.filter((check) => check.status === CHECK_FAIL)
if (blockers.length > 0) {
  for (const check of blockers) printCheck(check)
  fail('Не хватает того, что перечислено выше.')
}
console.log('  всё на месте')

// ---------------------------------------------------------------- 1. база и файлы

step('Поднимаю базу данных и хранилище файлов')
const compose = await run('docker', [
  'compose', 'up', '-d', 'postgres', 'minio', 'createbuckets',
])
if (compose.code !== 0) {
  const output = `${compose.stderr}\n${compose.stdout}`
  // Самая частая беда — порт занят чужой программой или контейнером другого проекта.
  // Без перевода человек видит английский стектрейс и не понимает, что делать.
  const busyPort = output.match(/Bind for [\d.:]*?:(\d+) failed: port is already allocated/)
  if (busyPort) {
    // Чаще всего порт держит НАШ же контейнер, поднятый под другим именем проекта: тогда
    // «выполните bun run stop» — бесполезный совет, потому что compose его не видит.
    // Называем контейнер поимённо (CC-26: советом «bun run stop» дело не решалось).
    const owner = await containerOnPort(busyPort[1])
    const ours = owner ? (await projectContainers()).includes(owner) : false
    fail('Не удалось поднять базу данных и хранилище файлов.',
      owner
        ? `Порт ${busyPort[1]} держит контейнер ${owner}.` + String.fromCharCode(10)
          + (ours
              ? 'Это контейнер этого же проекта — снимите его: bun run stop'
              : `Он поднят не этим проектом. Снять его: docker stop ${owner}`)
        : `Порт ${busyPort[1]} уже занят другой программой.` + String.fromCharCode(10)
          + 'Скорее всего, платформа (или другой проект) уже запущена.' + String.fromCharCode(10)
          + 'Выполните: bun run stop — и запустите снова.')
  }
  fail('Не удалось поднять базу данных и хранилище файлов.', output.trim())
}

const postgresError = await waitForPort(PORTS.postgres, { label: 'База данных', timeoutMs: 60_000 })
if (postgresError) fail(postgresError, 'Откройте Docker Desktop и проверьте, что контейнеры работают.')
const minioError = await waitForPort(PORTS.minio, { label: 'Хранилище файлов', timeoutMs: 60_000 })
if (minioError) fail(minioError)
console.log('  база и хранилище отвечают')

// ---------------------------------------------------------------- 2. миграции

step('Готовлю таблицы в базе данных')
const migrate = await run('bunx', ['prisma', 'migrate', 'deploy'], {
  cwd: `${repositoryRoot}/backend`,
})
if (migrate.code !== 0) {
  fail('Не удалось подготовить таблицы.', migrate.stderr.trim() || migrate.stdout.trim())
}
console.log('  таблицы готовы')

// ---------------------------------------------------------------- 3. сервисы

step('Запускаю сервис презентаций')
background('презентации', deckPython(), ['app.py'], { cwd: `${repositoryRoot}/services/deck` })
const deckError = await waitForHttp(`http://127.0.0.1:${PORTS.deck}/health`, {
  label: 'Сервис презентаций', timeoutMs: 60_000,
})
if (deckError) fail(deckError, 'Сообщения сервиса — выше, строки с пометкой «презентации».')
console.log('  сервис презентаций отвечает')

step('Запускаю сервер')
background('сервер', 'bun', ['run', 'dev'], { cwd: `${repositoryRoot}/backend` })
const backendError = await waitForHttp(`http://127.0.0.1:${PORTS.backend}/health`, {
  label: 'Сервер', timeoutMs: 90_000,
})
if (backendError) fail(backendError, 'Сообщения сервера — выше, строки с пометкой «сервер».')
console.log('  сервер отвечает')

step('Запускаю сайт')
// --strictPort: без него Vite при занятом порте молча уезжает на 5174, а проверка
// видит ответ СТАРОГО процесса на 5173 и рапортует об успехе. Пусть лучше упадёт.
background('сайт', 'bun', ['run', 'dev', '--', '--strictPort', '--port', String(PORTS.webapp)],
           { cwd: `${repositoryRoot}/webapp` })
// Именно по HTTP и именно по `localhost`: Vite слушает IPv6-петлю (::1), и проверка
// «занят ли порт 127.0.0.1» показывала «сайт не поднялся» у полностью рабочего сайта.
const webappError = await waitForHttp(BROWSER_URL, { label: 'Сайт', timeoutMs: 90_000 })
if (webappError) fail(webappError, 'Сообщения сайта — выше, строки с пометкой «сайт».')

// ---------------------------------------------------------------- готово

console.log('')
console.log('═'.repeat(52))
console.log('  Платформа запущена. Откройте в браузере:')
console.log('')
console.log(`      ${BROWSER_URL}`)
console.log('')
console.log('  Чтобы остановить — нажмите Ctrl+C в этом окне,')
console.log('  затем выполните: bun run stop')
console.log('═'.repeat(52))
console.log('')
