/**
 * SSE 解析。
 *
 * 检索流是 POST 触发的，浏览器自带的 EventSource 只支持 GET，
 * 所以这里用 fetch + ReadableStream 手工解析。
 */

export interface SSEMessage {
  event: string
  data: string
}

/** 帧边界：兼容 \n\n 与 \r\n\r\n 两种行尾。 */
const FRAME_BOUNDARY = /\r?\n\r?\n/

export async function* readSSE(response: Response): AsyncGenerator<SSEMessage> {
  if (!response.body) throw new Error('响应不包含可读流')

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      buffer += decoder.decode(value, { stream: true })

      let match = FRAME_BOUNDARY.exec(buffer)
      while (match !== null) {
        const frame = buffer.slice(0, match.index)
        buffer = buffer.slice(match.index + match[0].length)
        const message = parseFrame(frame)
        if (message) yield message
        match = FRAME_BOUNDARY.exec(buffer)
      }
    }
  } finally {
    reader.releaseLock()
  }
}

function parseFrame(frame: string): SSEMessage | null {
  let event = 'message'
  const dataLines: string[] = []

  for (const rawLine of frame.split('\n')) {
    const line = rawLine.replace(/\r$/, '')
    if (line.startsWith('event:')) event = line.slice(6).trim()
    else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
  }

  if (dataLines.length === 0) return null
  return { event, data: dataLines.join('\n') }
}

export function parseData<T>(message: SSEMessage): T {
  return JSON.parse(message.data) as T
}
