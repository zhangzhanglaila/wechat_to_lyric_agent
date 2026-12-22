/**
 * Minimal SSE-over-POST client with automatic reconnect.
 *
 * fetch() + ReadableStream is used instead of EventSource because the API
 * endpoints are POST with JSON bodies. If the connection drops mid-stream
 * (network blip, proxy timeout) before a terminal `final` / `error` event
 * arrives, the request is retried with exponential backoff.
 */
export async function postSSE(url, payload, options = {}) {
  const {
    signal,
    onEvent,
    maxRetries = 2,
    retryDelayMs = 800,
    onRetry,
  } = options

  let lastError = null
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    if (attempt > 0) {
      if (onRetry) onRetry(attempt, maxRetries)
      await sleep(retryDelayMs * attempt)
    }
    try {
      const terminal = await runOnce(url, payload, signal, onEvent)
      if (terminal) return
      lastError = new Error('连接提前中断')
    } catch (err) {
      if (err?.name === 'AbortError' || err?.noRetry) throw err
      lastError = err
    }
  }
  throw new Error(`连接中断，已重试 ${maxRetries} 次：${lastError?.message || '未知错误'}`)
}

async function runOnce(url, payload, signal, onEvent) {
  const resp = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
    signal,
  })
  if (!resp.ok) {
    let detail = ''
    try { detail = await resp.text() } catch {}
    const err = new Error(`HTTP ${resp.status}${detail ? `: ${detail}` : ''}`)
    err.status = resp.status
    // 4xx（除 408/429）属于请求本身的问题，不重试
    if (resp.status >= 400 && resp.status < 500 && resp.status !== 408 && resp.status !== 429) {
      err.noRetry = true
    }
    throw err
  }
  if (!resp.body) return false

  const reader = resp.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let terminal = false

  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const lines = buffer.split('\n')
    buffer = lines.pop() || ''
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue
      let evt
      try { evt = JSON.parse(line.slice(6)) } catch { continue }
      const stop = onEvent(evt)
      if (evt.step === 'final' || evt.step === 'error') terminal = true
      if (stop) {
        try { await reader.cancel() } catch {}
        return true
      }
    }
  }
  return terminal
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms))
}
