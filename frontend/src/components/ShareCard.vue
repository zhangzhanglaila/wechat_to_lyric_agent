<template>
  <div class="fixed inset-0 z-[100] bg-black/50 flex items-center justify-center p-4" @click.self="$emit('close')">
    <div class="bg-white rounded-2xl shadow-card max-w-lg w-full max-h-[92vh] overflow-y-auto p-4">
      <div class="flex items-center gap-2 mb-3">
        <div class="w-1 h-3 bg-bilibili-pink rounded-full"></div>
        <span class="text-sm font-bold">分享卡片</span>
        <button @click="$emit('close')" class="ml-auto text-xs text-text-tertiary hover:text-red-500">关闭 ✕</button>
      </div>

      <div class="rounded-xl overflow-hidden border border-border-light bg-gray-50">
        <canvas ref="canvasRef" class="w-full h-auto block"></canvas>
      </div>

      <div class="flex gap-2 mt-3 flex-wrap">
        <button
          @click="download"
          class="text-xs px-3 py-1.5 rounded-lg bg-bilibili-pink text-white hover:bg-bilibili-pink/90"
        >
          下载 PNG
        </button>
        <button
          @click="copyText"
          class="text-xs px-3 py-1.5 rounded-lg border border-border-light text-text-secondary hover:border-bilibili-blue"
        >
          {{ copied ? '已复制 ✓' : '复制歌词文本' }}
        </button>
        <span v-if="audioUrl" class="text-xs text-text-tertiary self-center">当前页面已有试听音频，可一起截图分享</span>
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'

const props = defineProps({
  result: { type: Object, required: true },
  audioUrl: { type: String, default: '' },
})
const emit = defineEmits(['close'])

const canvasRef = ref(null)
const copied = ref(false)
const WIDTH = 960
const HEIGHT = 1280

const SECTION_LABELS = { intro: '开场', verse: '主歌', pre_hook: '预副歌', chorus: '副歌', bridge: '桥段', outro: '结尾' }

function wrapText(ctx, text, maxWidth) {
  const lines = []
  let current = ''
  for (const ch of String(text || '')) {
    if (ctx.measureText(current + ch).width > maxWidth && current) {
      lines.push(current)
      current = ch
    } else {
      current += ch
    }
  }
  if (current) lines.push(current)
  return lines
}

function draw() {
  const canvas = canvasRef.value
  if (!canvas) return
  canvas.width = WIDTH
  canvas.height = HEIGHT
  const ctx = canvas.getContext('2d')
  const r = props.result || {}

  // 背景渐变
  const grad = ctx.createLinearGradient(0, 0, WIDTH, HEIGHT)
  grad.addColorStop(0, '#FDF2F8')
  grad.addColorStop(0.45, '#F4F5F7')
  grad.addColorStop(1, '#E8F6FD')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, WIDTH, HEIGHT)

  // 装饰圆
  ctx.fillStyle = 'rgba(251, 114, 153, 0.12)'
  ctx.beginPath()
  ctx.arc(WIDTH - 90, 130, 160, 0, Math.PI * 2)
  ctx.fill()
  ctx.fillStyle = 'rgba(0, 161, 214, 0.10)'
  ctx.beginPath()
  ctx.arc(90, HEIGHT - 110, 190, 0, Math.PI * 2)
  ctx.fill()

  // 顶部标签
  ctx.fillStyle = '#FB7299'
  ctx.font = 'bold 26px "PingFang SC", "Microsoft YaHei", sans-serif'
  ctx.fillText('WeChat2Song', 72, 86)
  ctx.fillStyle = '#99A2A4'
  ctx.font = '22px "PingFang SC", "Microsoft YaHei", sans-serif'
  ctx.textAlign = 'right'
  ctx.fillText('微信聊天记录 → 歌词 → 歌曲', WIDTH - 72, 86)
  ctx.textAlign = 'left'

  // 标题
  ctx.fillStyle = '#18191C'
  ctx.font = 'bold 68px "PingFang SC", "Microsoft YaHei", sans-serif'
  const title = `《${r.title || '未命名'}》`
  ctx.fillText(title.slice(0, 16), 72, 200)

  // 标签
  const tags = [r.style, r.bpm ? `BPM ${r.bpm}` : '', r.emotion].filter(Boolean)
  let tx = 72
  ctx.font = '24px "PingFang SC", "Microsoft YaHei", sans-serif'
  for (const tag of tags) {
    const w = ctx.measureText(tag).width + 36
    ctx.fillStyle = 'rgba(0, 161, 214, 0.10)'
    roundRect(ctx, tx, 236, w, 44, 22)
    ctx.fill()
    ctx.fillStyle = '#00A1D6'
    ctx.fillText(tag, tx + 18, 267)
    tx += w + 14
  }

  // 分隔线
  ctx.strokeStyle = 'rgba(24, 25, 28, 0.10)'
  ctx.lineWidth = 2
  ctx.beginPath()
  ctx.moveTo(72, 312)
  ctx.lineTo(WIDTH - 72, 312)
  ctx.stroke()

  // 歌词
  const sections = Array.isArray(r.sections) ? r.sections : []
  const flatLines = []
  for (const sec of sections) {
    const label = SECTION_LABELS[sec.type] || sec.type || ''
    if (label && sec.lines?.length) flatLines.push({ label, text: '', isLabel: true })
    for (const line of sec.lines || []) flatLines.push({ label, text: line, isLabel: false, isChorus: sec.type === 'chorus' || sec.type === 'hook' })
  }
  if (!flatLines.length) {
    for (const line of String(r.optimized_text || '').split('\n')) {
      if (line.trim()) flatLines.push({ label: '', text: line.trim(), isLabel: false })
    }
  }

  const areaTop = 350
  const areaBottom = HEIGHT - 150
  let fontSize = 34
  const lineHeightRatio = 1.55
  // 自动缩小字号直到放得下
  while (fontSize > 20) {
    const total = flatLines.reduce((acc, item) => acc + (item.isLabel ? 1.1 : 1) * fontSize * lineHeightRatio, 0)
    if (total <= areaBottom - areaTop) break
    fontSize -= 2
  }

  let y = areaTop + fontSize
  ctx.textAlign = 'left'
  for (const item of flatLines) {
    if (item.isLabel) {
      ctx.font = `bold 22px "PingFang SC", "Microsoft YaHei", sans-serif`
      ctx.fillStyle = '#00A1D6'
      ctx.fillText(item.label, 72, y)
      y += fontSize * lineHeightRatio
      continue
    }
    ctx.font = `${item.isChorus ? 'bold ' : ''}${fontSize}px "PingFang SC", "Microsoft YaHei", sans-serif`
    ctx.fillStyle = item.isChorus ? '#D94A7A' : '#18191C'
    const wrapped = wrapText(ctx, item.text, WIDTH - 144)
    for (const wline of wrapped) {
      if (y > areaBottom) break
      ctx.fillText(wline, 72, y)
      y += fontSize * lineHeightRatio
    }
  }

  // Hook
  if (r.hook) {
    ctx.font = 'bold 28px "PingFang SC", "Microsoft YaHei", sans-serif'
    ctx.fillStyle = '#FB7299'
    ctx.fillText(`Hook：${r.hook}`, 72, HEIGHT - 104)
  }

  // 底部
  ctx.fillStyle = '#99A2A4'
  ctx.font = '20px "PingFang SC", "Microsoft YaHei", sans-serif'
  ctx.fillText('粘贴聊天记录 → 中文歌词 → 可播放歌曲', 72, HEIGHT - 56)
  ctx.textAlign = 'right'
  ctx.fillText(r.path === 'demo' ? 'Demo 模式样例' : 'AI 创作', WIDTH - 72, HEIGHT - 56)
  ctx.textAlign = 'left'
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath()
  ctx.moveTo(x + r, y)
  ctx.arcTo(x + w, y, x + w, y + h, r)
  ctx.arcTo(x + w, y + h, x, y + h, r)
  ctx.arcTo(x, y + h, x, y, r)
  ctx.arcTo(x, y, x + w, y, r)
  ctx.closePath()
}

function download() {
  const canvas = canvasRef.value
  if (!canvas) return
  const link = document.createElement('a')
  link.download = `${props.result?.title || 'lyric'}-card.png`
  link.href = canvas.toDataURL('image/png')
  link.click()
}

async function copyText() {
  try {
    await navigator.clipboard.writeText(props.result?.optimized_text || '')
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch {}
  emit('close')
}

onMounted(draw)
</script>
