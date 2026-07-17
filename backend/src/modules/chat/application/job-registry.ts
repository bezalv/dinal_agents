import type { ChatStreamEvent } from '@dinal-agents/contracts'

type Observer = {
  buffer: ChatStreamEvent[]
  wake: (() => void) | null
  done: boolean
}

/**
 * In-memory pub/sub so a job run survives client disconnect: the detached run
 * publishes events here; SSE observers iterate them. An observer leaving does
 * NOT stop the run. Single backend instance only (ARCHITECTURE.md real-time
 * baseline) — a backend restart loses running jobs, so the startup zombie sweep
 * marks orphaned in-flight messages failed.
 */
export class JobRegistry {
  private readonly observers = new Map<string, Set<Observer>>()

  start(messageId: string): void {
    this.observers.set(messageId, new Set())
  }

  isRunning(messageId: string): boolean {
    return this.observers.has(messageId)
  }

  publish(messageId: string, event: ChatStreamEvent): void {
    const set = this.observers.get(messageId)
    if (!set) return
    for (const observer of set) {
      observer.buffer.push(event)
      observer.wake?.()
    }
  }

  /** Publish the terminal event(s) BEFORE calling finish so observers drain them. */
  finish(messageId: string): void {
    const set = this.observers.get(messageId)
    if (set) {
      for (const observer of set) {
        observer.done = true
        observer.wake?.()
      }
    }
    this.observers.delete(messageId)
  }

  async *observe(messageId: string): AsyncIterable<ChatStreamEvent> {
    const set = this.observers.get(messageId)
    if (!set) return
    const observer: Observer = { buffer: [], wake: null, done: false }
    set.add(observer)
    try {
      for (;;) {
        if (observer.buffer.length > 0) {
          yield observer.buffer.shift() as ChatStreamEvent
          continue
        }
        if (observer.done) return
        await new Promise<void>((resolve) => {
          observer.wake = resolve
        })
        observer.wake = null
      }
    } finally {
      set.delete(observer)
    }
  }
}
