export type ChatFailureKind =
  | 'chat_not_found'
  | 'agent_not_found'
  | 'agent_not_available'
  | 'message_not_retryable'
  | 'invalid_attachment'
  | 'input_required'
  | 'deck_unavailable'
  // CC-06: подтверждение раскладки не применимо (нет паузы предпросмотра / чужое сообщение)
  | 'layout_not_pending'
  // CC-06: правка раскладки указывает на несуществующий слайд/картинку
  | 'invalid_layout_edit'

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
