<template>
  <div class="card p-4">
    <div class="flex items-center gap-2 mb-3">
      <div class="w-1 h-3 bg-bilibili-blue rounded-full"></div>
      <span class="text-xs font-semibold text-text-secondary uppercase tracking-widest">生成历史</span>
      <span class="ml-auto text-xs text-text-tertiary">{{ items.length }} 条</span>
      <button
        v-if="items.length"
        @click="$emit('clear')"
        class="text-xs text-text-tertiary hover:text-red-500 ml-2"
      >
        清空
      </button>
    </div>

    <p v-if="!items.length" class="text-xs text-text-tertiary">还没有记录，生成歌词后会自动保存在本机浏览器。</p>

    <ul v-else class="space-y-2">
      <li
        v-for="item in items"
        :key="item.id"
        class="flex items-center gap-2 px-3 py-2 rounded-xl border border-border-light hover:border-bilibili-blue transition-colors cursor-pointer"
        @click="$emit('restore', item)"
      >
        <div class="min-w-0 flex-1">
          <p class="text-sm font-medium truncate">{{ item.title || '未命名' }}</p>
          <p class="text-xs text-text-tertiary truncate">
            {{ item.created_at }} · {{ item.style || '' }}<span v-if="item.bpm"> · BPM {{ item.bpm }}</span>
            <span v-if="item.hook"> · Hook: {{ item.hook }}</span>
          </p>
        </div>
        <span
          v-if="item.score !== undefined && item.score !== null"
          class="text-xs font-bold text-bilibili-pink flex-shrink-0"
        >{{ Number(item.score).toFixed(2) }}</span>
        <button
          @click.stop="$emit('remove', item.id)"
          class="text-xs text-text-tertiary hover:text-red-500 flex-shrink-0 px-1"
          title="删除这条记录"
        >
          ✕
        </button>
      </li>
    </ul>
  </div>
</template>

<script setup>
defineProps({ items: { type: Array, default: () => [] } })
defineEmits(['restore', 'remove', 'clear'])
</script>
