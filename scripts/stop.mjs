/**
 * Одна команда, гасящая платформу.
 *
 * Гасит и процессы (сайт, сервер, сервис презентаций), и контейнеры (база, хранилище).
 * Процессы ищутся ПО ПОРТАМ, а не по имени: окно с `start` могли закрыть крестиком, и
 * тогда дети остаются жить — а человек видит только «порт занят» на следующем запуске.
 *
 * Данные не удаляются: тома с базой и файлами остаются на месте, следующий запуск
 * поднимет всё с тем, что было.
 */
import { PORTS, isWindows, projectContainers, run } from './local-stack.mjs'

/** Кто слушает порт. Возвращает список PID.
 *
 * На Windows — через PowerShell, а не `netstat`: тот печатает состояние на языке системы
 * («ПРОСЛУШИВАНИЕ» вместо LISTENING) и в консольной кодировке, поэтому разбор его вывода
 * молча находил ноль процессов. Из-за этого `stop` рапортовал об успехе, порт оставался
 * занят зомби-процессом, и следующий `start` падал на сайте.
 */
async function pidsOnPort(port) {
  if (isWindows) {
    // Без символа `|` в аргументе: команды запускаются через shell, и вертикальную черту
    // он перехватывает как конвейер — команда молча превращалась в мусор.
    const { stdout } = await run('powershell', [
      '-NoProfile', '-Command',
      `"(Get-NetTCPConnection -LocalPort ${port} -State Listen -ErrorAction SilentlyContinue).OwningProcess"`,
    ])
    return [...new Set(stdout.split(/\r?\n/).map((line) => line.trim()).filter(Boolean))]
  }
  const { stdout } = await run('lsof', ['-ti', `tcp:${port}`, '-sTCP:LISTEN'])
  return stdout.split(/\r?\n/).map((line) => line.trim()).filter(Boolean)
}

console.log('')
console.log('Останавливаю платформу ДИНАЛ')
console.log('─'.repeat(52))

for (const [name, port] of Object.entries(PORTS)) {
  if (name === 'postgres' || name === 'minio') continue  // это контейнеры, они ниже
  const pids = await pidsOnPort(port)
  if (pids.length === 0) {
    console.log(`[✓] ${name} (порт ${port}) — уже остановлен`)
    continue
  }
  for (const pid of pids) {
    if (isWindows) await run('taskkill', ['/pid', pid, '/t', '/f'])
    else await run('kill', ['-TERM', pid])
  }
  console.log(`[✓] ${name} (порт ${port}) — остановлен`)
}

// Гасим ПО ФАКТУ: все контейнеры, поднятые из этого каталога, включая те, что кто-то
// поднял под другим именем проекта. `docker compose stop` видит только своё имя и молча
// оставлял чужого двойника занимать порт (CC-26).
const containers = await projectContainers()
const stopped = containers.length > 0
  ? await run('docker', ['stop', ...containers])
  : await run('docker', ['compose', 'stop'])
console.log(stopped.code === 0
  ? `[✓] база данных и хранилище файлов — остановлены${containers.length > 0 ? ` (${containers.join(', ')})` : ''}`
  : '[!] контейнеры остановить не удалось (возможно, Docker уже выключен)')

console.log('─'.repeat(52))
console.log('Готово. Данные сохранены — следующий запуск поднимет всё как было.')
console.log('Запустить снова: bun run start')
console.log('')
