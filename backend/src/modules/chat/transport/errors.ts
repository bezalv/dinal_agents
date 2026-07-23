import { AppError } from '../../../http/errors'
import { ChatFailure } from '../domain/errors'

export function toChatAppError(error: unknown): AppError {
  if (error instanceof AppError) return error
  if (error instanceof ChatFailure) {
    switch (error.kind) {
      case 'chat_not_found':
      case 'agent_not_found':
        return new AppError(404, 'NOT_FOUND', error.message)
      case 'agent_not_available':
      case 'input_required':
        return new AppError(422, 'UNPROCESSABLE_ENTITY', error.message)
      case 'message_not_retryable':
      case 'layout_not_pending':
        return new AppError(409, 'CONFLICT', error.message)
      case 'invalid_attachment':
      case 'invalid_layout_edit':
        return new AppError(400, 'BAD_REQUEST', error.message)
      case 'deck_unavailable':
        return new AppError(503, 'INTERNAL_ERROR', error.message)
    }
  }
  return new AppError(500, 'INTERNAL_ERROR', 'Unexpected chat error')
}

export async function executeChat<T>(operation: () => Promise<T>): Promise<T> {
  try {
    return await operation()
  } catch (error) {
    throw toChatAppError(error)
  }
}
