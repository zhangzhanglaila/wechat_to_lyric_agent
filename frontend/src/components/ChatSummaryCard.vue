<template>
  <div class="card p-4" v-if="summary">
    <div class="flex items-center gap-2 mb-3">
      <div class="w-1 h-3 bg-bilibili-blue rounded-full"></div>
      <span class="text-xs font-semibold text-text-secondary uppercase tracking-widest">聊天素材提取</span>
      <span class="ml-auto text-xs text-text-tertiary">{{ summary.message_count }} 条消息</span>
    </div>

    <div class="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
      <div class="bg-gray-50 rounded-lg p-3">
        <p class="text-text-tertiary mb-1">说话人</p>
        <div class="flex flex-wrap gap-1.5">
          <span v-for="p in summary.participants" :key="p.name" class="tag">
            {{ p.name }} · {{ p.count }} 条
          </span>
        </div>
      </div>
      <div class="bg-gray-50 rounded-lg p-3">
        <p class="text-text-tertiary mb-1">情绪倾向</p>
        <span class="text-bilibili-pink font-semibold">{{ summary.emotion }}</span>
        <span v-if="summary.time_span" class="text-text-tertiary ml-2">{{ summary.time_span }}</span>
      </div>
      <div class="bg-gray-50 rounded-lg p-3 md:col-span-2">
        <p class="text-text-tertiary mb-1">高频词</p>
        <div class="flex flex-wrap gap-1.5">
          <span v-for="k in summary.keywords" :key="k" class="tag bg-white">{{ k }}</span>
        </div>
      </div>
      <div class="bg-gray-50 rounded-lg p-3 md:col-span-2">
        <p class="text-text-tertiary mb-1">会写进歌词的原话</p>
        <ul class="space-y-1">
          <li v-for="g in summary.golden_lines" :key="g" class="text-text-secondary">「{{ g }}」</li>
        </ul>
      </div>
      <div v-if="summary.last_message" class="bg-gray-50 rounded-lg p-3 md:col-span-2">
        <p class="text-text-tertiary mb-1">最后一条消息</p>
        <p class="text-text-primary font-medium">「{{ summary.last_message }}」</p>
      </div>
    </div>
  </div>
</template>

<script setup>
defineProps({ summary: Object })
</script>
