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
