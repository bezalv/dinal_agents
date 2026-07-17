export type ChatFailureKind =
  | 'chat_not_found'
  | 'agent_not_found'
  | 'agent_not_available'
  | 'message_not_retryable'
  | 'invalid_attachment'
  | 'input_required'
  | 'deck_unavailable'

/**
 * Domain-level chat failure. Carries no HTTP status: the transport layer maps
 * `kind` to a stable API error (see transport/errors.ts).
 */
export class ChatFailure extends Error {
  constructor(
    public readonly kind: ChatFailureKind,
    message: string,
  ) {
    super(message)
    this.name = 'ChatFailure'
  }
}
