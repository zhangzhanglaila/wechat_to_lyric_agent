<template>
  <div class="min-h-screen bg-bg-primary text-text-primary font-sans">

    <!-- Header -->
    <header class="bg-white border-b border-border-light px-4 md:px-6 py-3 sticky top-0 z-50">
      <div class="max-w-7xl mx-auto flex items-center justify-between gap-3">
        <div class="flex items-center gap-3 min-w-0">
          <div class="w-8 h-8 rounded-lg bg-bilibili-blue flex items-center justify-center text-white font-bold text-sm flex-shrink-0">G</div>
          <div class="min-w-0">
            <h1 class="text-base font-bold tracking-wide truncate">WeChat2Song</h1>
            <p class="text-xs text-text-tertiary truncate hidden sm:block">微信聊天记录 → 中文歌词 → 可播放歌曲</p>
          </div>
        </div>
        <div class="flex items-center gap-2 flex-shrink-0">
          <button @click="testLLM" :disabled="llmLoading"
                  class="flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-full border border-border-light hover:border-bilibili-blue transition-colors">
            <span class="w-2 h-2 rounded-full" :class="llmStatus === 'ok' ? 'bg-green-500' : llmStatus === 'error' ? 'bg-red-500' : 'bg-gray-400'"></span>
            <span class="text-text-secondary">{{ llmStatusText }}</span>
          </button>
          <button @click="showHistory = !showHistory"
                  class="text-xs px-3 py-1.5 rounded-full border border-border-light hover:border-bilibili-blue transition-colors text-text-secondary">
            🕘 历史 <span v-if="historyItems.length">({{ historyItems.length }})</span>
          </button>
          <a href="/docs" target="_blank" class="hidden md:inline text-xs text-text-tertiary hover:text-bilibili-blue">API 文档</a>
        </div>
      </div>
    </header>

    <main class="max-w-7xl mx-auto px-4 md:px-6 py-5 grid grid-cols-1 lg:grid-cols-12 gap-5">

      <!-- Left: Input + Controls -->
      <div class="lg:col-span-4 flex flex-col gap-4">

        <!-- Input Card -->
        <div class="card p-5">
          <div class="flex items-center gap-2 mb-3">
            <div class="w-1.5 h-4 bg-bilibili-blue rounded-full"></div>
            <span class="text-sm font-bold">输入</span>
            <label class="ml-auto text-xs text-bilibili-blue cursor-pointer hover:underline">
              导入 JSON
              <input type="file" accept=".json,.txt" class="hidden" @change="onImportFile" />
            </label>
          </div>
          <textarea
            v-model="inputText"
            class="w-full bg-gray-50 border border-border-light rounded-xl px-3 py-2.5 text-sm
                   placeholder-text-tertiary resize-none focus:outline-none focus:border-bilibili-blue focus:ring-2 focus:ring-bilibili-blue/20"
            rows="7"
            placeholder="粘贴微信聊天记录（小明：xxx）、WeFlow/ChatLab 导出的 JSON，或一句主题关键词..."
          />
          <div class="flex gap-2 mt-3 flex-wrap">
            <select v-model="mode" class="bg-gray-50 border border-border-light rounded-lg px-2 py-1.5 text-xs flex-1 min-w-[90px]">
              <option value="lyrics">🎵 歌词</option>
              <option value="poem">📝 诗歌</option>
            </select>
            <button @click="generate" :disabled="loading || !inputText.trim()"
                    class="flex items-center justify-center gap-2 bg-bilibili-blue hover:bg-bilibili-blue/90 text-white rounded-lg px-3 py-1.5 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed flex-1 min-w-[90px]">
              <svg v-if="loading" class="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none">
                <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="3" stroke-dasharray="20 40" stroke-linecap="round"/>
              </svg>
              <span>{{ loading ? '生成中...' : '▶ 生成歌词' }}</span>
            </button>
            <button @click="cancelGenerate" v-if="loading"
                    class="text-xs px-3 py-1.5 rounded-lg border border-border-light text-text-secondary hover:text-red-500 hover:border-red-300">
              取消
            </button>
            <button @click="sing" :disabled="singing || !lyricForSing.trim()"
                    class="flex items-center justify-center gap-1.5 bg-bilibili-pink hover:bg-bilibili-pink/90 text-white rounded-lg px-3 py-1.5 text-sm font-medium disabled:opacity-50 disabled:cursor-not-allowed">
              <svg v-if="singing" class="w-4 h-4 animate-spin" viewBox="0 0 24 24" fill="none">
                <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="3" stroke-dasharray="20 40" stroke-linecap="round"/>
              </svg>
              <span>{{ singing ? '演唱中...' : '🎤 生成歌曲' }}</span>
            </button>
            <button @click="cancelSing" v-if="singing"
                    class="text-xs px-3 py-1.5 rounded-lg border border-border-light text-text-secondary hover:text-red-500 hover:border-red-300">
              取消
            </button>
          </div>
        </div>

        <!-- Control Panel -->
        <div class="card p-5">
          <div class="flex items-center gap-2 mb-4">
            <div class="w-1.5 h-4 bg-bilibili-pink rounded-full"></div>
            <span class="text-sm font-bold">控制面板</span>
          </div>

          <div class="space-y-4">
            <div>
              <label class="label">风格 Style</label>
              <select v-model="style" class="input">
                <option value="douyin_sad">💧 抖音伤感</option>
                <option value="rap">🎤 中文说唱</option>
                <option value="emo_pop">🔥 Emo流行</option>
                <option value="pop">💗 流行 Pop</option>
                <option value="heartbreak">💔 失恋</option>
                <option value="folk">🎸 民谣</option>
                <option value="jay_chou">🎹 周杰伦式</option>
                <option value="modern" v-if="mode === 'poem'">🌙 现代诗</option>
                <option value="classical" v-if="mode === 'poem'">🏯 古典诗</option>
                <option value="imagist" v-if="mode === 'poem'">✨ 意象派</option>
                <option value="diary" v-if="mode === 'poem'">📖 日记体</option>
              </select>
            </div>

            <div class="grid grid-cols-2 gap-3">
              <div>
                <label class="label">表达方式</label>
                <select v-model="expression" class="input">
                  <option value="">自动</option>
                  <option value="direct">直接</option>
                  <option value="metaphor">隐喻</option>
                  <option value="self_mock">自嘲</option>
                </select>
              </div>
              <div>
                <label class="label">句长</label>
                <select v-model="lyricDensity" :disabled="mode === 'poem'" class="input disabled:opacity-50">
                  <option value="">自动</option>
                  <option value="short">短句</option>
                  <option value="medium">中等</option>
                  <option value="long">长句</option>
                </select>
              </div>
            </div>

            <div>
              <label class="label flex justify-between">
                <span>情绪强度</span>
                <span class="text-bilibili-blue font-bold">{{ intensity }}</span>
              </label>
              <input type="range" v-model.number="intensity" min="0" max="1" step="0.1" class="w-full accent-bilibili-blue" />
            </div>

            <!-- Advanced -->
            <div>
              <label class="flex items-center gap-2 text-xs text-text-secondary cursor-pointer py-1">
                <input type="checkbox" v-model="advancedMode" class="w-4 h-4 rounded accent-bilibili-pink" />
                高级模式（多候选 + LLM 评审，更慢）
              </label>
              <div v-if="advancedMode" class="mt-2">
                <label class="label flex justify-between">
                  <span>候选数</span>
                  <span class="text-bilibili-blue font-bold">{{ candidates }}</span>
                </label>
                <input type="range" v-model.number="candidates" min="2" max="3" step="1" class="w-full accent-bilibili-blue" />
              </div>
            </div>

            <!-- Sing options -->
            <div class="pt-3 border-t border-border-light">
              <div class="flex items-center gap-2 mb-3">
                <div class="w-1 h-3 bg-bilibili-pink rounded-full"></div>
                <span class="text-xs font-semibold text-text-secondary">唱歌设置</span>
              </div>
              <div class="grid grid-cols-2 gap-3">
                <div>
                  <label class="label">模式</label>
                  <select v-model="singMode" class="input">
                    <option value="full">歌声 + 伴奏</option>
                    <option value="instrumental">纯伴奏</option>
                    <option value="vocal_only">纯人声</option>
                    <option value="speech">TTS 朗读对照</option>
                  </select>
                </div>
                <div>
                  <label class="label">语速 BPM（0=默认）</label>
                  <input type="number" v-model.number="tempo" min="0" max="200" class="input" />
                </div>
              </div>
              <div class="grid grid-cols-2 gap-3 mt-3">
                <div>
                  <label class="label flex justify-between"><span>伴奏</span><span>{{ instVolume }}</span></label>
                  <input type="range" v-model.number="instVolume" min="0" max="1" step="0.05" class="w-full accent-bilibili-blue" />
                </div>
                <div>
                  <label class="label flex justify-between"><span>人声</span><span>{{ vocalVolume }}</span></label>
                  <input type="range" v-model.number="vocalVolume" min="0" max="1" step="0.05" class="w-full accent-bilibili-blue" />
                </div>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- Right: Results -->
      <div class="lg:col-span-8 flex flex-col gap-4">

        <HistoryPanel
          v-if="showHistory"
          :items="historyItems"
          @restore="restoreHistory"
          @remove="removeHistory"
          @clear="clearHistory"
        />

        <ChatSummaryCard v-if="chatSummary" :summary="chatSummary" />

        <LivePipeline v-if="loading || pipelineSteps.length > 0" :steps="pipelineSteps" title="Lyric Pipeline" />

        <div v-if="errorMessage" class="bg-red-50 border border-red-200 rounded-2xl p-4 text-sm text-red-600">
          <div class="font-semibold mb-1">生成失败</div>
          <div>{{ errorMessage }}</div>
          <div v-if="errorHint" class="mt-1 text-xs text-red-500">{{ errorHint }}</div>
          <div v-if="requestId" class="mt-2 text-xs text-red-400">Request ID: {{ requestId }}</div>
          <button @click="generate" class="mt-2 text-xs px-3 py-1 rounded border border-red-300 hover:bg-red-100">重试</button>
        </div>

        <div v-if="loading || streamingText"
             class="card p-5">
          <div class="flex items-center gap-2 mb-4">
            <div class="w-1 h-3 bg-bilibili-blue rounded-full"></div>
            <span class="text-xs font-semibold text-text-secondary uppercase tracking-widest">Live Output</span>
            <span class="ml-auto text-xs text-text-tertiary">生成中 {{ elapsedSeconds.toFixed(1) }}s</span>
          </div>
          <p class="min-h-32 text-sm leading-7 whitespace-pre-wrap">{{ streamingText || '正在等待模型输出...' }}</p>
        </div>

        <ResultComparison
          v-if="result && !loading"
          :result="result"
          :rewriting-index="rewritingIndex"
          :rewrite-error="rewriteError"
          @rewrite="onRewriteSection"
          @share="shareCardOpen = true"
        />

        <ShareCard
          v-if="shareCardOpen && result"
          :result="result"
          :audio-url="audioUrl"
          @close="shareCardOpen = false"
        />

        <LivePipeline v-if="singing || singPipelineSteps.length > 0" :steps="singPipelineSteps" title="Sing Pipeline" />

        <div v-if="audioUrl" class="card p-5">
          <div class="flex items-center gap-2 mb-3">
            <div class="w-1 h-3 bg-bilibili-pink rounded-full"></div>
            <span class="text-xs font-semibold text-text-secondary uppercase tracking-widest">Audio Player</span>
            <span class="ml-auto text-xs text-text-tertiary">{{ singInfo }}</span>
          </div>
          <audio ref="audioPlayer" :src="audioUrl" controls class="w-full rounded-lg"></audio>
          <div class="flex gap-2 mt-3 flex-wrap">
            <a :href="audioUrl" :download="singFilename"
               class="text-xs px-3 py-1.5 rounded-lg bg-bilibili-pink text-white hover:bg-bilibili-pink/90">
              下载 {{ singFilename }}
            </a>
            <span v-if="singMeta" class="text-xs text-text-tertiary self-center">{{ singMeta }}</span>
          </div>
        </div>

        <div v-if="singErrorMessage" class="bg-red-50 border border-red-200 rounded-2xl p-4 text-sm text-red-600">
          <div class="font-semibold mb-1">唱歌失败</div>
          <div>{{ singErrorMessage }}</div>
          <div v-if="singErrorHint" class="mt-1 text-xs text-red-500">{{ singErrorHint }}</div>
          <button @click="sing" class="mt-2 text-xs px-3 py-1 rounded border border-red-300 hover:bg-red-100">重试</button>
        </div>

        <!-- Empty state -->
        <div v-if="!loading && pipelineSteps.length === 0 && !result"
             class="card p-10 flex flex-col items-center gap-4 text-center">
          <div class="w-16 h-16 rounded-2xl bg-bilibili-blue/10 flex items-center justify-center">
            <svg width="30" height="30" viewBox="0 0 24 24" fill="none" class="text-bilibili-blue">
              <path d="M9 18V5l12-2v13" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>
              <circle cx="6" cy="18" r="3" fill="currentColor"/>
              <circle cx="18" cy="16" r="3" fill="currentColor"/>
            </svg>
          </div>
          <div>
            <p class="font-medium">粘贴微信聊天记录，生成一首能唱的中文歌</p>
            <p class="text-text-tertiary text-sm mt-1">支持纯文本「昵称：内容」、WeFlow / ChatLab 导出的 JSON</p>
            <p class="text-text-tertiary text-xs mt-1">没配 API Key 也能用 Demo 模式完整体验流程</p>
          </div>
          <button @click="loadExample" class="text-xs px-3 py-1.5 rounded-lg border border-border-light hover:border-bilibili-blue">
            填入示例聊天记录
          </button>
        </div>
      </div>
    </main>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import LivePipeline from './components/LivePipeline.vue'
import ResultComparison from './components/ResultComparison.vue'
import ChatSummaryCard from './components/ChatSummaryCard.vue'
import HistoryPanel from './components/HistoryPanel.vue'
import ShareCard from './components/ShareCard.vue'

const EXAMPLE_CHAT = `小明：亲爱的，新年快乐！
小红：新年快乐呀～今年是我们在一起的第三年了
小明：记得我们第一次见面是在咖啡店
小红：你当时穿了一条白裙子
小明：下周我们一起去看樱花吧
小红：拉钩上吊，一百年不许变`

const inputText = ref('')
const mode = ref('lyrics')
const style = ref('douyin_sad')
const expression = ref('')
const lyricDensity = ref('')
const intensity = ref(0.8)
const candidates = ref(2)
const advancedMode = ref(false)

// sing options
const singMode = ref('full')
const tempo = ref(0)
const instVolume = ref(0.6)
const vocalVolume = ref(0.85)

const loading = ref(false)
const pipelineSteps = ref([])
const result = ref(null)
const streamingText = ref('')
const errorMessage = ref('')
const requestId = ref('')
const elapsedSeconds = ref(0)
const chatSummary = ref(null)
let elapsedTimer = null
let generateController = null

const llmStatus = ref('unknown')
const llmStatusText = ref('LLM 状态')
const llmLoading = ref(false)

const singing = ref(false)
const singPipelineSteps = ref([])
const audioUrl = ref('')
const singFilename = ref('')
const singMeta = ref('')
const singErrorMessage = ref('')
let singController = null

// section rewrite state
const rewritingIndex = ref(null)
const rewriteError = ref('')

// history state
const HISTORY_KEY = 'w2s_history_v1'
const HISTORY_LIMIT = 20
const showHistory = ref(false)
const shareCardOpen = ref(false)
const historyItems = ref(loadHistory())
const errorCode = ref('')
const singErrorCode = ref('')

const ERROR_HINTS = {
  EMPTY_INPUT: '请先粘贴聊天记录或输入主题。',
  LLM_NOT_CONFIGURED: '还没有配置 LLM：复制 .env.example 为 .env 并填入 OPENAI_API_KEY，或设置 DEMO_MODE=1 使用内置样例。',
  LLM_AUTH_ERROR: 'API Key 无效或无权限：检查 .env 中的 OPENAI_API_KEY / OPENAI_API_BASE / MODEL_NAME。',
  LLM_RATE_LIMIT: '请求被限流，请稍等几十秒后重试。',
  LLM_TIMEOUT: '模型响应超时，可以重试或换用更短的输入。',
  GENERATION_ERROR: '生成过程出错，请重试；如持续失败请查看服务端日志。',
  SING_TIMEOUT: '歌曲生成超时，尝试缩短歌词或减少段落。',
  INVALID_LYRICS: '歌词格式有误或为空，请先生成或粘贴有效歌词。',
  SING_ERROR: '唱歌过程出错，请重试。',
  INTERNAL_ERROR: '服务内部错误，请查看服务端日志。',
  EMPTY_LYRICS: '歌词为空，请先点击「生成歌词」。',
}

const errorHint = computed(() => ERROR_HINTS[errorCode.value] || '')
const singErrorHint = computed(() => ERROR_HINTS[singErrorCode.value] || '')

function loadHistory() {
  try {
    const raw = localStorage.getItem(HISTORY_KEY)
    const arr = raw ? JSON.parse(raw) : []
    return Array.isArray(arr) ? arr : []
  } catch {
    return []
  }
}

function persistHistory(next) {
  historyItems.value = next.slice(0, HISTORY_LIMIT)
  try {
    localStorage.setItem(HISTORY_KEY, JSON.stringify(historyItems.value))
  } catch {}
}

function saveHistory(data) {
  if (!data || !data.title) return
  const entry = {
    id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
    created_at: new Date().toLocaleString('zh-CN', { hour12: false }),
    title: data.title,
    style: data.style || '',
    style_key: data.style_key || '',
    bpm: data.bpm || 0,
    emotion: data.emotion || '',
    hook: data.hook || '',
    score: data.optimized_score,
    path: data.path || '',
    result: {
      title: data.title,
      style: data.style || '',
      style_key: data.style_key || '',
      bpm: data.bpm || 0,
      emotion: data.emotion || '',
      mode: data.mode || 'lyrics',
      path: data.path || '',
      story: data.story || {},
      sections: data.sections || [],
      hook: data.hook || '',
      lyric_text: data.lyric_text || '',
      lyric_marked: data.lyric_marked || '',
      lrc: data.lrc || '',
      optimized_text: data.optimized_text || '',
      optimized_hook: data.optimized_hook || '',
      optimized_score: data.optimized_score || 0,
      optimized_score_details: data.optimized_score_details || {},
      explanation: data.explanation || null,
      candidates: data.candidates || [],
      chat_summary: data.chat_summary || null,
      observability: data.observability || null,
    },
  }
  const deduped = historyItems.value.filter((x) => x.title !== entry.title || x.created_at !== entry.created_at)
  persistHistory([entry, ...deduped])
}

function restoreHistory(item) {
  if (!item?.result) return
  result.value = item.result
  streamingText.value = item.result.optimized_text || ''
  chatSummary.value = item.result.chat_summary || null
  pipelineSteps.value = []
  errorMessage.value = ''
  showHistory.value = false
}

function removeHistory(id) {
  persistHistory(historyItems.value.filter((x) => x.id !== id))
}

function clearHistory() {
  persistHistory([])
}

const lyricForSing = computed(() => {
  if (result.value?.lyric_marked) return result.value.lyric_marked
  return streamingText.value
})

const singInfo = computed(() => {
  if (!result.value?.title) return singFilename.value
  return `《${result.value.title}》 · ${singFilename.value}`
})

function loadExample() {
  inputText.value = EXAMPLE_CHAT
}

function onImportFile(e) {
  const file = e.target.files?.[0]
  if (!file) return
  const reader = new FileReader()
  reader.onload = () => {
    inputText.value = String(reader.result || '')
    e.target.value = ''
  }
  reader.readAsText(file, 'utf-8')
}

async function testLLM() {
  llmLoading.value = true
  llmStatusText.value = '测试中...'
  try {
    const resp = await fetch('/api/test_llm')
    const data = await resp.json()
    if (data.status === 'success') {
      llmStatus.value = 'ok'
      llmStatusText.value = `LLM 正常 (${data.elapsed}s)`
    } else {
      llmStatus.value = 'error'
      llmStatusText.value = 'LLM 失败'
    }
  } catch {
    llmStatus.value = 'error'
    llmStatusText.value = '网络错误'
  } finally {
    llmLoading.value = false
  }
}

function cancelGenerate() {
  try { generateController?.abort() } catch {}
}

async function generate() {
  if (!inputText.value.trim() || loading.value) return

  loading.value = true
  pipelineSteps.value = []
  result.value = null
  streamingText.value = ''
  errorMessage.value = ''
  errorCode.value = ''
  requestId.value = ''
  chatSummary.value = null
  elapsedSeconds.value = 0
  const startedAt = performance.now()
  elapsedTimer = window.setInterval(() => {
    elapsedSeconds.value = (performance.now() - startedAt) / 1000
  }, 100)
  generateController = new AbortController()

  const payload = {
    text: inputText.value,
    mode: mode.value,
    style: style.value || undefined,
    intensity: intensity.value,
    expression: expression.value || undefined,
    lyric_density: lyricDensity.value || undefined,
    candidates: advancedMode.value ? candidates.value : 1,
    advanced_mode: advancedMode.value,
    explain: true,
  }

  try {
    const resp = await fetch('/api/generate/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: generateController.signal,
    })
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}: ${await resp.text()}`)
    }

    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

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

        if (evt.data?.request_id) requestId.value = evt.data.request_id
        if (evt.step === 'token') {
          streamingText.value = evt.data?.partial_text || streamingText.value
          continue
        }
        pipelineSteps.value.push(evt)

        if (evt.step === 'parse' && evt.data?.kind === 'chat' && evt.data.summary) {
          chatSummary.value = evt.data.summary
        }
        if (evt.step === 'error') {
          errorMessage.value = evt.msg || '生成失败'
          errorCode.value = evt.data?.code || ''
          loading.value = false
          try { await reader.cancel() } catch {}
          return
        }
        if (evt.step === 'final') {
          result.value = evt.data
          streamingText.value = evt.data?.optimized_text || streamingText.value
          saveHistory(evt.data)
        }
      }
    }
  } catch (err) {
    if (err.name === 'AbortError') {
      errorMessage.value = '已取消生成'
    } else {
      console.error('Generate failed:', err)
      errorMessage.value = err.message
    }
  } finally {
    loading.value = false
    if (elapsedTimer) {
      window.clearInterval(elapsedTimer)
      elapsedTimer = null
    }
  }
}

function cancelSing() {
  try { singController?.abort() } catch {}
}

async function onRewriteSection({ index, preset, instruction }) {
  if (!result.value || rewritingIndex.value !== null) return
  rewritingIndex.value = index
  rewriteError.value = ''
  const lyric = {
    title: result.value.title || '',
    style: result.value.style_key || style.value,
    bpm: result.value.bpm || 0,
    emotion: result.value.emotion || '',
    story: result.value.story || {},
    sections: result.value.sections || [],
    mode: result.value.mode || mode.value,
  }
  try {
    const resp = await fetch('/api/generate/rewrite-section', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        lyric,
        section_index: index,
        preset,
        instruction: instruction || '',
        style: result.value.style_key || style.value,
        mode: result.value.mode || mode.value,
        chat_summary: chatSummary.value || result.value.chat_summary || null,
      }),
    })
    const data = await resp.json().catch(() => ({}))
    if (!resp.ok) {
      throw new Error(data.detail || `HTTP ${resp.status}`)
    }
    // 用改写后的结构化结果更新当前结果，保留其它展示字段
    result.value = {
      ...result.value,
      ...data,
      path: result.value.path,
      explanation: result.value.explanation,
      candidates: result.value.candidates,
      chat_summary: result.value.chat_summary,
      observability: result.value.observability,
      style: result.value.style || data.style,
      style_key: result.value.style_key || data.style_key,
    }
    streamingText.value = data.optimized_text || streamingText.value
    // 歌词已变化：若已有旧音频，给出提示（音频保留，用户可重新生成）
    if (audioUrl.value) {
      singMeta.value = (singMeta.value ? singMeta.value + ' · ' : '') + '歌词已改写，可重新生成歌曲'
    }
  } catch (err) {
    console.error('Rewrite section failed:', err)
    rewriteError.value = err.message || '改写失败'
  } finally {
    rewritingIndex.value = null
  }
}

async function sing() {
  if (!lyricForSing.value.trim() || singing.value) return

  singing.value = true
  singPipelineSteps.value = []
  audioUrl.value = ''
  singFilename.value = ''
  singMeta.value = ''
  singErrorMessage.value = ''
  singErrorCode.value = ''
  singController = new AbortController()

  const payload = {
    lyrics: lyricForSing.value,
    style: style.value,
    mode: singMode.value,
    tempo: tempo.value,
    instrumental_volume: instVolume.value,
    vocal_volume: vocalVolume.value,
  }

  try {
    const resp = await fetch('/api/sing/stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      signal: singController.signal,
    })
    if (!resp.ok) {
      throw new Error(`HTTP ${resp.status}: ${await resp.text()}`)
    }

    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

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

        singPipelineSteps.value.push(evt)

        if (evt.step === 'error') {
          singErrorMessage.value = evt.msg || '演唱失败'
          singErrorCode.value = evt.data?.code || ''
          singing.value = false
          try { await reader.cancel() } catch {}
          return
        }
        if (evt.step === 'final' && evt.data) {
          audioUrl.value = evt.data.audio_url || ''
          singFilename.value = evt.data.filename || ''
          const bits = []
          if (evt.data.duration) bits.push(`时长约 ${evt.data.duration}s`)
          if (evt.data.bpm) bits.push(`BPM ${evt.data.bpm}`)
          if (evt.data.melody_key) bits.push(`调性 ${evt.data.melody_key}`)
          if (evt.data.vocal_mode) bits.push(`人声 ${evt.data.vocal_mode}`)
          singMeta.value = bits.join(' · ')
        }
      }
    }
  } catch (err) {
    if (err.name === 'AbortError') {
      singErrorMessage.value = '已取消唱歌'
    } else {
      console.error('Sing failed:', err)
      singErrorMessage.value = err.message
    }
  } finally {
    singing.value = false
  }
}
</script>
