import { e2ePassword, expect, test, uniqueEmail } from '../helpers/test'

async function register(page: import('@playwright/test').Page, email: string) {
  await page.goto('/')
  await page.getByRole('tab', { name: 'Register' }).click()
  await page.getByLabel('Name').fill('Chat E2E User')
  await page.getByLabel('Email').fill(email)
  await page.getByLabel('Password').fill(e2ePassword)
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: 'Session is active' })).toBeVisible()
}

test('creates a chat, streams a reply, and keeps the conversation after reload', async ({ page }) => {
  await register(page, uniqueEmail('chat-e2e'))

  await page.getByRole('link', { name: 'Chat' }).click()

  // Both first-version agents are available in the selector.
  await expect(page.getByRole('option', { name: /Пиарщик/ })).toBeEnabled()
  await expect(page.getByRole('option', { name: /Презентатор/ })).toBeEnabled()

  await page.getByTestId('new-chat-button').click()

  // Scope by data-role: the fake reply quotes the user's text, so filtering the
  // whole thread by the message alone would match both bubbles.
  const userMessage = page.locator('[data-testid="chat-message"][data-role="user"]')
  const assistantMessage = page.locator('[data-testid="chat-message"][data-role="assistant"]')

  const message = 'Привет, напиши пост про запуск продукта'
  await page.getByTestId('composer-input').fill(message)
  await page.getByTestId('composer-send').click()

  // User message is shown, and the fake agent streams a reply to completion.
  await expect(userMessage.filter({ hasText: message })).toBeVisible()
  await expect(assistantMessage.filter({ hasText: 'Черновик готов' })).toBeVisible()

  // The conversation survives a full reload (session restore + persisted chat).
  await page.reload()
  await page.getByRole('link', { name: 'Chat' }).click()

  await expect(userMessage.filter({ hasText: message })).toBeVisible()
  await expect(assistantMessage.filter({ hasText: 'Черновик готов' })).toBeVisible()
})

test('presenter builds a deck artifact from text; the download link is live and survives reload', async ({
  page,
  request,
}) => {
  await register(page, uniqueEmail('presenter-e2e'))

  await page.getByRole('link', { name: 'Chat' }).click()
  await page.getByTestId('agent-select').selectOption('presenter')
  await page.getByTestId('new-chat-button').click()

  await page.getByTestId('composer-input').fill('Материал: рассказ про запуск нового продукта.')
  await page.getByTestId('composer-send').click()

  // The generated artifact appears with a working download link.
  const download = page.getByTestId('artifact-download')
  await expect(download).toBeVisible()
  const href = await download.getAttribute('href')
  expect(href).toBeTruthy()
  const artifactResponse = await request.get(href as string)
  expect(artifactResponse.status()).toBe(200)

  // Survives a full reload (persisted artifact + fresh presigned link).
  await page.reload()
  await page.getByRole('link', { name: 'Chat' }).click()
  await expect(page.getByTestId('artifact-download')).toBeVisible()
})

// CC-06: скрин → пауза предпросмотра → обрыв вкладки не теряет раскладку →
// подтверждение кнопкой → рендер → живой артефакт.
test('presenter with a screenshot pauses on layout preview; confirm builds the deck', async ({
  page,
  request,
}) => {
  await register(page, uniqueEmail('layout-e2e'))

  await page.getByRole('link', { name: 'Chat' }).click()
  await page.getByTestId('agent-select').selectOption('presenter')
  await page.getByTestId('new-chat-button').click()

  // Крошечный валидный PNG (1x1): фейковому deck-клиенту контент не важен, но
  // upload-путь (presign -> PUT в MinIO) проходит по-настоящему.
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==',
    'base64',
  )
  await page.getByTestId('composer-file-input').setInputFiles({
    name: 'IMG_2026.png',
    mimeType: 'image/png',
    buffer: png,
  })
  await expect(page.getByTestId('composer-attachments')).toContainText('IMG_2026.png')

  await page.getByTestId('composer-input').fill('Продающий текст с доказательством на 1 132 269 ₽.')
  await page.getByTestId('composer-send').click()

  // Job встал на паузу предпросмотра: раскладка видна, артефакта ещё нет.
  await expect(page.getByTestId('layout-preview')).toBeVisible()
  await expect(page.getByTestId('layout-placement')).toContainText('IMG_2026.png')
  await expect(page.getByTestId('artifact-download')).toHaveCount(0)

  // Обрыв вкладки: перезагрузка НЕ теряет раскладку (она persisted на backend).
  await page.reload()
  await page.getByRole('link', { name: 'Chat' }).click()
  await expect(page.getByTestId('layout-preview')).toBeVisible()

  // Подтверждение кнопкой -> рендер -> артефакт с живой ссылкой.
  await page.getByTestId('layout-confirm').click()
  const download = page.getByTestId('artifact-download')
  await expect(download).toBeVisible()
  const href = await download.getAttribute('href')
  expect(href).toBeTruthy()
  expect((await request.get(href as string)).status()).toBe(200)
})

// Пауза принадлежит своему чату. Раскладка живёт в состоянии хука, общего на все чаты,
// поэтому без привязки к чату она рисуется над соседним — а кнопка «Подтвердить» уходит
// на /api/chats/<открытый>/messages/<чужой> и приносит 404 вместо сборки.
test('пауза предпросмотра не протекает в соседний чат и возвращается в свой', async ({ page }) => {
  await register(page, uniqueEmail('layout-scope-e2e'))

  await page.getByRole('link', { name: 'Chat' }).click()
  await page.getByTestId('agent-select').selectOption('presenter')
  await page.getByTestId('new-chat-button').click()

  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==',
    'base64',
  )
  await page.getByTestId('composer-file-input').setInputFiles({
    name: 'IMG_2026.png',
    mimeType: 'image/png',
    buffer: png,
  })
  await expect(page.getByTestId('composer-attachments')).toContainText('IMG_2026.png')
  await page.getByTestId('composer-input').fill('Продающий текст с доказательством на 1 132 269 ₽.')
  await page.getByTestId('composer-send').click()

  await expect(page.getByTestId('layout-preview')).toBeVisible()

  // Второй чат: раскладка первого сюда не относится и показываться не должна, а ввод
  // обязан быть живым — сборка соседнего чата его не блокирует.
  await page.getByTestId('new-chat-button').click()
  await expect(page.getByTestId('layout-preview')).toHaveCount(0)
  await expect(page.getByTestId('composer-input')).toBeEnabled()

  // Возврат в свой чат: пауза на месте — её не стёрли, а только скрыли от чужого.
  // Ищем по заголовку, а не по позиции: список отсортирован по времени изменения.
  await page.getByTestId('chat-list-item').filter({ hasText: 'Продающий текст' }).click()
  await expect(page.getByTestId('layout-preview')).toBeVisible()
  await expect(page.getByTestId('layout-placement')).toContainText('IMG_2026.png')
})
