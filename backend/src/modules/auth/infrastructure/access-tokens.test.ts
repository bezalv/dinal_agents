import { describe, expect, test } from 'bun:test'

import type { AppEnv } from '../../../env'
import { signAccessToken, verifyAccessToken } from './access-tokens'

const env: AppEnv = {
  PORT: 3000,
  DATABASE_URL: 'postgresql://superuser:superpassword@localhost:54329/dinal_agents',
  JWT_SECRET: '12345678901234567890123456789012',
  CORS_ORIGINS: ['http://localhost:5173'],
  ACCESS_TOKEN_TTL_SECONDS: 60,
  REFRESH_TOKEN_TTL_DAYS: 30,
  COOKIE_SECURE: false,
  SPACES_UPLOAD_MAX_BYTES: 10 * 1024 * 1024,
  SPACES_UPLOAD_URL_TTL_SECONDS: 900,
  SPACES_DOWNLOAD_URL_TTL_SECONDS: 300,
  SPACES_PUBLIC_CACHE_CONTROL: 'public, max-age=31536000, immutable',
  POLZA_API_KEY: 'test-polza-key',
  POLZA_BASE_URL: 'https://polza.ai/api/v1',
  CHAT_LLM_FAKE: true,
  SPACES_FORCE_PATH_STYLE: false,
  DECK_SERVICE_URL: 'http://127.0.0.1:8787',
  DECK_FAKE: true,
  DECK_ARTIFACT_MAX_BYTES: 25 * 1024 * 1024,
  ATTACHMENT_MAX_PHOTOS: 20,
}

describe('access tokens', () => {
  test('signs and verifies session-scoped JWT payloads', async () => {
    const token = await signAccessToken(
      {
        sub: 'user_1',
        sessionId: 'session_1',
        email: 'user@example.com',
      },
      env,
    )

    await expect(verifyAccessToken(token, env)).resolves.toEqual({
      sub: 'user_1',
      sessionId: 'session_1',
      email: 'user@example.com',
    })
  })
})
