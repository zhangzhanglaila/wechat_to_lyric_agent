<template>
  <div class="card p-5">
    <div class="flex items-center gap-2 mb-4 flex-wrap">
      <div class="w-1 h-3 bg-bilibili-pink rounded-full"></div>
      <span class="text-xs font-semibold text-text-secondary uppercase tracking-widest">Generated Result</span>
      <span v-if="result.title" class="text-base font-bold text-text-primary ml-1">《{{ result.title }}》</span>
      <span class="tag">{{ result.style }}</span>
      <span v-if="result.bpm" class="tag">BPM {{ result.bpm }}</span>
      <span class="tag">{{ result.emotion }}</span>
      <span v-if="result.path === 'demo'" class="tag bg-yellow-50 border-yellow-200 text-yellow-700">Demo 模式</span>
      <div class="ml-auto flex items-center gap-2">
        <ScoreBar :score="result.optimized_score || 0" color="pink" />
        <span class="text-xs font-bold text-bilibili-pink">{{ (result.optimized_score || 0).toFixed(2) }}</span>
      </div>
    </div>

    <!-- 结构化歌词 -->
    <div v-if="result.sections?.length" class="space-y-3">
      <div v-for="(sec, i) in result.sections" :key="i" class="flex gap-3">
        <span class="text-[11px] w-12 flex-shrink-0 pt-0.5 text-bilibili-blue font-semibold">{{ sectionLabel(sec.type) }}</span>
        <p class="text-sm leading-7 text-text-primary whitespace-pre-wrap flex-1">{{ sec.lines.join('\n') }}</p>
      </div>
    </div>
    <p v-else class="text-sm leading-7 text-text-primary whitespace-pre-wrap">{{ result.optimized_text }}</p>

    <div v-if="result.hook" class="mt-4 pt-3 border-t border-border-light text-xs">
      <span class="text-text-tertiary">Hook：</span>
      <span class="text-bilibili-pink font-semibold">{{ result.hook }}</span>
    </div>

    <!-- 候选（高级模式） -->
    <div v-if="result.candidates?.length > 1" class="mt-4 pt-3 border-t border-border-light">
      <p class="text-xs text-text-tertiary mb-2">其他候选</p>
      <details v-for="c in result.candidates" :key="c.index" class="mb-2">
        <summary class="text-xs cursor-pointer text-text-secondary">
          候选 {{ c.index }} · 质量分 {{ c.score?.toFixed ? c.score.toFixed(2) : c.score }}
          <span v-if="c.hook" class="text-bilibili-pink">· Hook: {{ c.hook }}</span>
        </summary>
        <p class="mt-1 text-xs leading-6 text-text-secondary whitespace-pre-wrap">{{ c.text }}</p>
      </details>
      <p v-if="result.explanation?.judge_reason" class="text-xs text-text-tertiary mt-1">
        LLM 评审理由：{{ result.explanation.judge_reason }}
      </p>
    </div>

    <!-- 质量分详情 -->
    <div v-if="details.length" class="mt-4 pt-3 border-t border-border-light grid grid-cols-2 md:grid-cols-3 gap-2">
      <div v-for="d in details" :key="d.key" class="flex items-center gap-2 text-xs">
        <span class="text-text-tertiary w-20">{{ d.label }}</span>
        <div class="flex-1 h-1.5 bg-gray-100 rounded-full overflow-hidden">
          <div class="h-full bg-bilibili-blue" :style="{ width: `${d.value * 100}%` }"></div>
        </div>
        <span class="w-8 text-right text-text-secondary">{{ d.value.toFixed(2) }}</span>
      </div>
    </div>

    <!-- 操作 -->
    <div class="mt-4 pt-3 border-t border-border-light flex gap-2 flex-wrap">
      <button @click="copyLyrics" class="text-xs px-3 py-1.5 rounded-lg border border-border-light hover:border-bilibili-blue transition-colors">
        {{ copied ? '已复制 ✓' : '复制歌词' }}
      </button>
      <button @click="copyLrc" class="text-xs px-3 py-1.5 rounded-lg border border-border-light hover:border-bilibili-blue transition-colors">
        {{ lrcCopied ? '已复制 LRC ✓' : '复制 LRC' }}
      </button>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import ScoreBar from './ScoreBar.vue'

const props = defineProps({ result: Object })
const copied = ref(false)
const lrcCopied = ref(false)

const LABELS = { intro: '开场', verse: '主歌', pre_hook: '预副歌', chorus: '副歌', bridge: '桥段', outro: '结尾' }
const sectionLabel = (t) => LABELS[t] || t

const DETAIL_LABELS = {
  structure: '结构',
  line_length: '句长',
  rhyme: '押韵',
  detail: '素材引用',
  hook: 'Hook',
  freshness: '去套话',
}
const details = computed(() => {
  const d = props.result?.optimized_score_details || {}
  return Object.entries(DETAIL_LABELS)
    .filter(([k]) => typeof d[k] === 'number')
    .map(([k, label]) => ({ key: k, label, value: d[k] }))
})

async function copyLyrics() {
  try {
    await navigator.clipboard.writeText(props.result.optimized_text || '')
    copied.value = true
    setTimeout(() => (copied.value = false), 1500)
  } catch {}
}
async function copyLrc() {
  try {
    await navigator.clipboard.writeText(props.result.lrc || '')
    lrcCopied.value = true
    setTimeout(() => (lrcCopied.value = false), 1500)
  } catch {}
}
</script>
