/**
 * Общее для локального запуска: где что лежит, чем проверяется, как ждать готовности.
 *
 * Пользователь этих скриптов — не программист. Поэтому здесь нет «правильных» ошибок с
 * трассировкой: каждая проблема должна называться по-русски и говорить, что нажать.
 */
import { spawn } from 'node:child_process'
import { existsSync, readFileSync } from 'node:fs'
import { createConnection } from 'node:net'
import { platform } from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

export const repositoryRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
export const isWindows = platform() === 'win32'

/** Порты, на которых живут части платформы. Один источник — их печатает и `doctor`. */
export const PORTS = {
  webapp: 5173,
  backend: 3000,
  deck: 8787,
  postgres: 54329,
  minio: 9000,
}

export const BROWSER_URL = `http://localhost:${PORTS.webapp}`

/** Путь к python внутри venv сервиса презентаций — разный на Windows и на macOS/Linux. */
export function deckPython() {
  const venv = path.join(repositoryRoot, 'services', 'deck', '.venv')
  return isWindows
    ? path.join(venv, 'Scripts', 'python.exe')
    : path.join(venv, 'bin', 'python')
}

/** Запустить команду и дождаться конца. Возвращает {code, stdout, stderr}, не бросает. */
export function run(command, args, options = {}) {
  return new Promise((resolve) => {
    const child = spawn(command, args, {
      cwd: options.cwd ?? repositoryRoot,
      env: { ...process.env, ...options.env },
      shell: isWindows,
      windowsHide: true,
    })
    let stdout = ''
    let stderr = ''
    child.stdout?.on('data', (chunk) => { stdout += chunk })
    child.stderr?.on('data', (chunk) => { stderr += chunk })
    child.on('error', (error) => resolve({ code: -1, stdout, stderr: String(error) }))
    child.on('close', (code) => resolve({ code: code ?? -1, stdout, stderr }))
  })
}

/** Свободен ли порт (никто не слушает). */
export function portIsFree(port, host = '127.0.0.1') {
  return new Promise((resolve) => {
    const socket = createConnection({ port, host })
    const done = (free) => { socket.destroy(); resolve(free) }
    socket.setTimeout(700)
    socket.on('connect', () => done(false))
    socket.on('timeout', () => done(true))
    socket.on('error', () => done(true))
  })
}

/** Дождаться, пока на порту кто-то ответит. `null`, если дождались; иначе текст ошибки. */
export async function waitForPort(port, { label, timeoutMs = 90_000 }) {
  const deadline = Date.now() + timeoutMs
  while (Date.now() < deadline) {
    if (!(await portIsFree(port))) return null
    await new Promise((r) => setTimeout(r, 500))
  }
  return `${label} не поднялся за ${Math.round(timeoutMs / 1000)} секунд (порт ${port} молчит).`
}

/** Дождаться ответа HTTP-адреса — надёжнее порта: сервис мог занять порт, но ещё не отвечать. */
export async function waitForHttp(url, { label, timeoutMs = 90_000, expectOk = false }) {
  const deadline = Date.now() + timeoutMs
  let lastError = 'нет ответа'
  while (Date.now() < deadline) {
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(3000) })
      if (!expectOk || response.ok) return null
      lastError = `ответил кодом ${response.status}`
    } catch (error) {
      lastError = error instanceof Error ? error.message : String(error)
    }
    await new Promise((r) => setTimeout(r, 500))
  }
  return `${label} не ответил за ${Math.round(timeoutMs / 1000)} секунд (${lastError}).`
}

/** Прочитать .env в объект. Значения не печатаем нигде — только факт заполненности. */
export function readEnvFile(relativePath) {
  const file = path.join(repositoryRoot, relativePath)
  if (!existsSync(file)) return null
  const values = {}
  for (const rawLine of readFileSync(file, 'utf8').split(/\r?\n/)) {
    const line = rawLine.trim()
    if (!line || line.startsWith('#') || !line.includes('=')) continue
    const separator = line.indexOf('=')
    const key = line.slice(0, separator).trim()
    let value = line.slice(separator + 1).trim()
    if ((value.startsWith('"') && value.endsWith('"')) ||
        (value.startsWith("'") && value.endsWith("'"))) {
      value = value.slice(1, -1)
    }
    values[key] = value
  }
  return values
}

/** Ключи, без которых платформа не поедет, и где их взять — человеческим языком. */
export const REQUIRED_ENV = [
  {
    file: 'backend/.env',
    example: 'backend/.env.example',
    keys: [
      { key: 'DATABASE_URL', hint: 'адрес базы. Возьмите строку из backend/.env.example как есть.' },
      { key: 'JWT_SECRET', hint: 'любая длинная случайная строка — придумайте сами.' },
      { key: 'POLZA_API_KEY', hint: 'ключ доступа к нейросетям. Личный кабинет polza.ai → API-ключи.' },
      { key: 'SPACES_ACCESS_KEY_ID', hint: 'логин локального хранилища файлов. В backend/.env.example он уже указан.' },
      { key: 'SPACES_SECRET_ACCESS_KEY', hint: 'пароль локального хранилища файлов. Тоже есть в backend/.env.example.' },
    ],
  },
  {
    file: 'services/deck/.env',
    example: 'services/deck/.env.example',
    keys: [
      { key: 'POLZA_API_KEY', hint: 'тот же ключ polza.ai, что и в backend/.env.' },
    ],
  },
]

export const CHECK_OK = 'ok'
export const CHECK_FAIL = 'fail'
export const CHECK_WARN = 'warn'

const MARK = { [CHECK_OK]: '[✓]', [CHECK_FAIL]: '[✗]', [CHECK_WARN]: '[!]' }

export function printCheck({ status, title, detail }) {
  console.log(`${MARK[status] ?? '[ ]'} ${title}`)
  if (detail) for (const line of String(detail).split('\n')) console.log(`      ${line}`)
}

/** Все проверки готовности. Возвращает список результатов — их печатает `doctor`. */
export async function collectChecks() {
  const checks = []

  const docker = await run('docker', ['info', '--format', '{{.ServerVersion}}'])
  checks.push(docker.code === 0
    ? { status: CHECK_OK, title: `Docker запущен (версия ${docker.stdout.trim()})` }
    : {
        status: CHECK_FAIL,
        title: 'Docker не запущен',
        detail: isWindows
          ? 'Откройте программу Docker Desktop и дождитесь, пока значок кита перестанет мигать.\nПотом запустите проверку снова.'
          : 'Запустите Docker Desktop (или сервис docker) и дождитесь его готовности.',
      })

  const bun = await run('bun', ['--version'])
  checks.push(bun.code === 0
    ? { status: CHECK_OK, title: `Bun установлен (версия ${bun.stdout.trim()})` }
    : {
        status: CHECK_FAIL,
        title: 'Bun не установлен',
        detail: 'Это программа, которая запускает сайт и сервер. Установите с https://bun.sh и откройте окно заново.',
      })

  const python = deckPython()
  if (existsSync(python)) {
    const version = await run(python, ['--version'])
    checks.push({ status: CHECK_OK, title: `Python для сервиса презентаций готов (${version.stdout.trim() || version.stderr.trim()})` })
  } else {
    checks.push({
      status: CHECK_FAIL,
      title: 'Не готов Python для сервиса презентаций',
      detail: 'Один раз выполните в папке services/deck:\n'
        + '  python -m venv .venv\n'
        + (isWindows ? '  .venv\\Scripts\\pip install -r requirements.txt' : '  .venv/bin/pip install -r requirements.txt'),
    })
  }

  for (const group of REQUIRED_ENV) {
    const values = readEnvFile(group.file)
    if (!values) {
      checks.push({
        status: CHECK_FAIL,
        title: `Нет файла с настройками ${group.file}`,
        detail: `Скопируйте ${group.example} рядом и назовите ${path.basename(group.file)}, затем заполните ключи.`,
      })
      continue
    }
    const missing = group.keys.filter(({ key }) => !values[key])
    checks.push(missing.length === 0
      ? { status: CHECK_OK, title: `Настройки ${group.file} заполнены` }
      : {
          status: CHECK_FAIL,
          title: `В ${group.file} не хватает ключей`,
          detail: missing.map(({ key, hint }) => `${key} — ${hint}`).join('\n'),
        })
  }

  // Порты проверяются ВСЕ, включая базу и хранилище. Раньше эти два пропускались как
  // «их поднимает docker», и `doctor` рапортовал «порты свободны» ровно перед тем, как
  // `start` падал на занятом 9000 (CC-26). Сказать, ЧЕМ занят порт, полезнее, чем молчать.
  const busy = []
  for (const [name, port] of Object.entries(PORTS)) {
    if (await portIsFree(port)) continue
    const owner = await containerOnPort(port)
    busy.push(owner ? `${port} (${name}) — контейнер ${owner}` : `${port} (${name})`)
  }
  checks.push(busy.length === 0
    ? { status: CHECK_OK, title: 'Нужные порты свободны' }
    : {
        status: CHECK_WARN,
        title: `Порты заняты: ${busy.join(', ')}`,
        detail: 'Похоже, платформа уже запущена. Если это так — всё в порядке.\n'
          + 'Если нет, выполните команду остановки: bun run stop',
      })

  checks.push(await chromiumCheck())

  return checks
}


const SPLIT_LINES = /\r?\n/

/** Имя docker-контейнера, который держит порт (или null, если порт занят не контейнером). */
export async function containerOnPort(port) {
  const { code, stdout } = await run('docker', [
    'ps', '--filter', `publish=${port}`, '--format', '{{.Names}}',
  ])
  if (code !== 0) return null
  return stdout.split(SPLIT_LINES).map((line) => line.trim()).filter(Boolean)[0] ?? null
}


/**
 * Браузер для сборки колоды. С CC-27 презентация верстается в Chromium (Playwright), и
 * без установленного браузера сборка падает уже ПОСЛЕ работы модели — то есть после
 * оплаченного планирования.
 */
export async function chromiumCheck() {
  const python = deckPython()
  if (!existsSync(python)) {
    return {
      status: CHECK_WARN,
      title: 'Браузер для сборки презентаций не проверен',
      detail: 'Сначала поставьте Python для сервиса презентаций (пункт выше).',
    }
  }
  // Спрашиваем сам playwright, где браузер и стоит ли он: `--dry-run` печатает путь
  // установки, ничего не качая. Пробный запуск браузера для проверки — дороже и
  // капризнее (короткоживущий процесс отдаёт TargetClosedError на ровном месте).
  const { code, stdout } = await run(python, ['-m', 'playwright', 'install', '--dry-run', 'chromium'])
  const location = stdout.split(SPLIT_LINES)
    .map((line) => line.trim())
    .find((line) => line.startsWith('Install location:'))
  const executable = location ? location.replace('Install location:', '').trim() : ''
  return code === 0 && executable && existsSync(executable)
    ? { status: CHECK_OK, title: 'Браузер для сборки презентаций на месте (Chromium)' }
    : {
        status: CHECK_FAIL,
        title: 'Нет браузера для сборки презентаций',
        detail: 'Колода верстается в Chromium. Установите его командой:' + String.fromCharCode(10)
          + (isWindows
              ? '  services\\deck\\.venv\\Scripts\\python.exe -m playwright install chromium'
              : '  services/deck/.venv/bin/python -m playwright install chromium'),
      }
}


/**
 * Контейнеры ЭТОГО репозитория, как бы ни назывался compose-проект.
 *
 * Compose выводит имя проекта из имени каталога, но его можно задать снаружи
 * (`COMPOSE_PROJECT_NAME`), и тогда `docker compose stop` не видит контейнеры, поднятые
 * под другим именем из того же каталога. Ровно так порт 9000 держал MinIO этого же
 * проекта, `stop` рапортовал об успехе, а `start` падал на «порт занят» (CC-26).
 * Метку `com.docker.compose.project.working_dir` ставит сам compose — по ней и ищем.
 */
export async function projectContainers() {
  const { code, stdout } = await run('docker', [
    'ps', '-a', '--filter', `label=com.docker.compose.project.working_dir=${repositoryRoot}`,
    '--format', '{{.Names}}',
  ])
  if (code !== 0) return []
  return stdout.split(SPLIT_LINES).map((line) => line.trim()).filter(Boolean)
}
