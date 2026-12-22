<template>
  <div class="card p-4">
    <div class="flex items-center gap-2 mb-4">
      <div class="w-1 h-3 bg-bilibili-blue rounded-full"></div>
      <span class="text-xs font-semibold text-text-secondary uppercase tracking-widest">
        {{ title || 'Pipeline' }}
      </span>
      <span v-if="lastElapsed != null" class="ml-auto text-xs text-text-tertiary">
        ⏱ {{ lastElapsed }}s
      </span>
      <span v-if="isComplete" class="ml-auto text-xs text-green-600 font-medium ml-3">✓ 完成</span>
    </div>

    <div class="space-y-1.5">
      <div
        v-for="(evt, i) in mergedSteps"
        :key="i"
        class="flex items-center gap-3 px-3 py-2 rounded-lg text-xs border"
        :class="stepClass(evt)"
      >
        <div class="flex-shrink-0 w-5 flex items-center justify-center">
          <span v-if="isError(evt)" class="text-red-500">✗</span>
          <span v-else-if="isCompleteStep(evt)" class="text-green-500">✓</span>
          <span v-else class="text-bilibili-blue">
            <svg class="w-3.5 h-3.5 animate-spin" viewBox="0 0 24 24" fill="none">
              <circle cx="12" cy="12" r="10" stroke="currentColor" stroke-width="3" stroke-dasharray="20 60" stroke-linecap="round"/>
            </svg>
          </span>
        </div>

        <span class="font-mono font-semibold w-24 flex-shrink-0 text-text-secondary">
          {{ stepLabel(evt.step) }}
        </span>

        <span class="flex-1 text-text-tertiary truncate" :title="evt.msg">{{ evt.msg }}</span>

        <span v-if="evt.data?.score !== undefined" class="flex-shrink-0 text-bilibili-pink font-bold">
          {{ typeof evt.data.score === 'number' ? evt.data.score.toFixed(2) : evt.data.score }}
        </span>
        <span v-if="evt.elapsed" class="flex-shrink-0 text-text-tertiary">
          {{ evt.elapsed }}s
        </span>
      </div>
    </div>

    <div v-if="!isComplete && steps.length > 0" class="mt-3">
      <div class="h-1 bg-gray-100 rounded overflow-hidden">
        <div class="h-full bg-bilibili-blue/60 animate-pulse" style="width: 100%"></div>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed } from 'vue'

const props = defineProps({
  steps: { type: Array, default: () => [] },
  title: { type: String, default: '' },
})

// 合并同名 step（保留最新一条；token 不展示）
const mergedSteps = computed(() => {
  const out = []
  for (const evt of props.steps) {
    if (evt.step === 'token') continue
    const existing = out.findIndex(s => s.step === evt.step)
    if (existing >= 0) out[existing] = evt
    else out.push(evt)
  }
  return out
})

const isError = (evt) => evt.step === 'error'
const isCompleteStep = (evt) => ['final', 'done'].includes(evt.step)
const isComplete = computed(() => props.steps.some(e => e.step === 'final' || e.step === 'error'))
const lastElapsed = computed(() => {
  const last = props.steps[props.steps.length - 1]
  return last?.elapsed ?? null
})

const stepClass = (evt) => {
  if (isError(evt)) return 'bg-red-50 border-red-200'
  if (isCompleteStep(evt)) return 'bg-green-50 border-green-200'
  return 'bg-bilibili-blue/5 border-bilibili-blue/20'
}

const LABELS = {
  parse: '解析素材',
  emotion: '情绪倾向',
  prompt: '构造 Prompt',
  llm: 'LLM 创作',
  rewrite: '定向重写',
  generate: '多候选',
  candidate: '候选完成',
  rank: 'LLM 评审',
  melody: '生成旋律',
  midi: 'MIDI 编曲',
  synth: '渲染伴奏',
  vocal: '合成歌声',
  mix: '混音母带',
  final: '完成',
  error: '出错',
}

const stepLabel = (step) => LABELS[step] || step
</script>
