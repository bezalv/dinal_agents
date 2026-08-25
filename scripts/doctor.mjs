/**
 * «Проверь, всё ли на месте» — команда, которую можно запустить и переслать результат.
 *
 * Печатает список с галочками. Ничего не чинит и ничего не запускает: задача — назвать
 * проблему так, чтобы человек понял, что нажать, или чтобы её понял тот, кому он покажет вывод.
 */
import { CHECK_FAIL, CHECK_WARN, PORTS, collectChecks, printCheck } from './local-stack.mjs'

const checks = await collectChecks()

console.log('')
console.log('Проверка платформы ДИНАЛ')
console.log('─'.repeat(52))
for (const check of checks) printCheck(check)
console.log('─'.repeat(52))

const failed = checks.filter((check) => check.status === CHECK_FAIL)
const warned = checks.filter((check) => check.status === CHECK_WARN)

if (failed.length === 0) {
  console.log('Всё на месте. Запуск: bun run start')
  if (warned.length > 0) console.log('Есть замечания выше — посмотрите, если что-то пойдёт не так.')
  console.log(`После запуска откройте в браузере: http://localhost:${PORTS.webapp}`)
} else {
  console.log(`Не готово: ${failed.length} ${failed.length === 1 ? 'пункт' : 'пункта'}.`)
  console.log('Исправьте по подсказкам выше и запустите проверку снова: bun run doctor')
  console.log('Если непонятно — скопируйте весь этот вывод и отправьте разработчику.')
  process.exitCode = 1
}
console.log('')
