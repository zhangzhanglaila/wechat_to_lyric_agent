<template>
  <div class="card p-5">
    <div class="flex items-center gap-2 mb-4 flex-wrap">
      <div class="w-1 h-3 bg-bilibili-pink rounded-full"></div>
      <span class="text-xs font-semibold text-text-secondary uppercase tracking-widest">Generated Result</span>
      <span v-if="result.title" class="text-base font-bold text-text-primary ml-1">《{{ result.title }}》</span>
      <span class="tag">{{ result.style }}</span>
      <span v-if="result.bpm" class="tag">BPM {{ result.bpm }}</span>
      <span v-if="result.emotion" class="tag">{{ result.emotion }}</span>
      <span v-if="result.path === 'demo'" class="tag bg-yellow-50 border-yellow-200 text-yellow-700">Demo 模式</span>
      <div class="ml-auto flex items-center gap-2">
        <ScoreBar :score="result.optimized_score || 0" color="pink" />
        <span class="text-xs font-bold text-bilibili-pink">{{ (result.optimized_score || 0).toFixed(2) }}</span>
      </div>
    </div>

    <!-- 故事线（story） -->
    <div v-if="storyItems.length" class="mb-4 flex flex-wrap gap-2 text-xs">
      <span v-for="item in storyItems" :key="item.key" class="px-2 py-1 rounded-lg bg-gray-50 border border-border-light text-text-secondary">
        <span class="text-text-tertiary">{{ item.label }}：</span>{{ item.value }}
      </span>
    </div>

    <!-- 结构化歌词 -->
    <div v-if="result.sections?.length" class="space-y-3">
      <div v-for="(sec, i) in result.sections" :key="i" class="rounded-xl border border-border-light px-3 py-2">
        <div class="flex items-center gap-2">
          <span class="text-[11px] w-12 flex-shrink-0 text-bilibili-blue font-semibold">{{ sectionLabel(sec.type) }}</span>
          <p class="text-sm leading-7 text-text-primary whitespace-pre-wrap flex-1">{{ sec.lines.join('\n') }}</p>
          <button
            v-if="!rewritingIndex && editable"
            @click="openEditor(i)"
            class="flex-shrink-0 text-xs px-2 py-1 rounded-lg border border-border-light text-text-tertiary hover:text-bilibili-blue hover:border-bilibili-blue transition-colors self-start"
            title="只重写这一段，其它段落不变"
          >
            ✎ 改写
          </button>
          <span v-if="rewritingIndex === i" class="flex-shrink-0 text-xs text-bilibili-blue self-start">改写中...</span>
        </div>

        <!-- 局部改写编辑器 -->
        <div v-if="editingIndex === i" class="mt-2 pt-2 border-t border-border-light">
          <div class="flex flex-wrap gap-1.5 mb-2">
            <button
              v-for="p in presets"
              :key="p.key"
              @click="selectedPreset = p.key"
              class="text-xs px-2 py-1 rounded-lg border transition-colors"
              :class="selectedPreset === p.key
                ? 'bg-bilibili-blue/10 border-bilibili-blue text-bilibili-blue'
                : 'border-border-light text-text-secondary hover:border-bilibili-blue'"
            >
              {{ p.label }}
            </button>
          </div>
          <div class="flex gap-2">
            <input
              v-model="instruction"
              type="text"
              placeholder="补充改写要求（可选），例如：多用雨天的意象"
              class="input flex-1"
              @keyup.enter="submitRewrite"
            />
            <button
              @click="submitRewrite"
              class="text-xs px-3 py-1.5 rounded-lg bg-bilibili-blue text-white hover:bg-bilibili-blue/90"
            >
              确认改写
            </button>
            <button
              @click="closeEditor"
              class="text-xs px-3 py-1.5 rounded-lg border border-border-light text-text-secondary"
            >
              取消
            </button>
          </div>
          <p v-if="sec.type === 'chorus' || sec.type === 'hook'" class="text-xs text-text-tertiary mt-1.5">
            副歌改写会同步替换所有副歌段落，保证两次副歌逐字一致。
          </p>
        </div>
      </div>
    </div>
    <p v-else class="text-sm leading-7 text-text-primary whitespace-pre-wrap">{{ result.optimized_text }}</p>

    <div class="mt-4 pt-3 border-t border-border-light flex items-center gap-3 flex-wrap">
      <div v-if="result.hook" class="text-xs">
        <span class="text-text-tertiary">Hook：</span>
        <span class="text-bilibili-pink font-semibold">{{ result.hook }}</span>
      </div>
      <span v-if="result.lyric_marked" class="text-xs text-text-tertiary">可点每段右侧「改写」让 AI 只重写这一段</span>
    </div>

    <div v-if="rewriteError" class="mt-2 text-xs text-red-500">{{ rewriteError }}</div>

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
      <button @click="emit('share')" class="text-xs px-3 py-1.5 rounded-lg border border-bilibili-pink/40 text-bilibili-pink hover:bg-bilibili-pink/5 transition-colors">
        🖼 生成分享卡片
      </button>
    </div>
  </div>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import ScoreBar from './ScoreBar.vue'

const props = defineProps({
  result: Object,
  rewritingIndex: { type: Number, default: null },
  rewriteError: { type: String, default: '' },
})
const emit = defineEmits(['rewrite', 'share'])

const copied = ref(false)
const lrcCopied = ref(false)
const editingIndex = ref(null)
const selectedPreset = ref('keep_meaning')
const instruction = ref('')

const editable = computed(() => Boolean(props.result?.sections?.length))

const presets = [
  { key: 'keep_meaning', label: '换个说法' },
  { key: 'shorter', label: '更短' },
  { key: 'longer', label: '更长' },
  { key: 'more_colloquial', label: '更口语' },
  { key: 'more_poetic', label: '更有画面' },
  { key: 'rhyme', label: '加强押韵' },
  { key: 'change_hook', label: '换核心句' },
]

const LABELS = { intro: '开场', verse: '主歌', pre_hook: '预副歌', chorus: '副歌', bridge: '桥段', outro: '结尾' }
const sectionLabel = (t) => LABELS[t] || t

const STORY_LABELS = { relationship: '关系', turning_point: '转折', ending: '结尾' }
const storyItems = computed(() => {
  const story = props.result?.story || {}
  return Object.entries(STORY_LABELS)
    .filter(([k]) => story[k])
    .map(([k, label]) => ({ key: k, label, value: story[k] }))
})

const DETAIL_LABELS = {
  structure: '结构',
  line_length: '句长',
  rhyme: '押韵',
  double_rhyme: '双押',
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

watch(() => props.result, () => {
  editingIndex.value = null
})

function openEditor(i) {
  editingIndex.value = i
  selectedPreset.value = 'keep_meaning'
  instruction.value = ''
}

function closeEditor() {
  editingIndex.value = null
}

function submitRewrite() {
  if (editingIndex.value == null) return
  emit('rewrite', {
    index: editingIndex.value,
    preset: selectedPreset.value,
    instruction: instruction.value.trim(),
  })
  editingIndex.value = null
}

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
