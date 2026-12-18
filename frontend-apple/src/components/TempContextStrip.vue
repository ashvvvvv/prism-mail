<script setup>
import { computed } from 'vue'
import { useMailStore } from '../stores/mail'
import { remainingInfo, remainingLong, formatExpiry } from '../utils/tempMailbox.js'
import { Timer, Copy, TimerReset, ArrowUpRight } from 'lucide-vue-next'

const store = useMailStore()

const mb = computed(() => (store.currentMailbox?.is_temp ? store.currentMailbox : null))

const note = computed(() => {
  const m = mb.value
  if (!m) return ''
  const n = String(m.name || '').trim()
  if (!n || n === m.prefix || n === m.address) return ''
  return n
})

const info = computed(() => (mb.value ? remainingInfo(mb.value.expires_at, store.nowTick) : null))
const longText = computed(() => (mb.value ? remainingLong(mb.value.expires_at, store.nowTick) : ''))
const expiryText = computed(() => (mb.value ? formatExpiry(mb.value.expires_at) : ''))
const isRenewing = computed(() => Boolean(mb.value && store.renewingMailboxId === mb.value.id))

const handleRenew = async () => {
  if (!mb.value || isRenewing.value) return
  try {
    await store.renewTempMailbox(mb.value.id)
  } catch {}
}
</script>

<template>
  <div
    v-if="mb"
    :class="[
      'temp-strip px-3.5 py-2 mac-hairline-b flex-shrink-0',
      info?.urgent ? 'temp-strip--urgent' : ''
    ]"
  >
    <div class="flex items-center gap-2 min-w-0">
      <Timer
        :class="[
          'w-[14px] h-[14px] stroke-[1.9] flex-shrink-0',
          info?.urgent ? 'temp-ink-urgent' : 'text-[var(--apple-blue)]'
        ]"
      />
      <p class="min-w-0 flex-1 truncate text-[12.5px] leading-[1.3]">
        <span v-if="note" class="font-medium text-[var(--label-primary)]">{{ note }}</span>
        <span v-else class="text-[var(--label-secondary)]">临时邮箱 · 未填写备注</span>
      </p>
      <span
        v-if="info"
        :class="[
          'text-[11.5px] font-medium tabular-nums flex-shrink-0',
          info.expired ? 'text-[var(--apple-red)]' : info.urgent ? 'temp-ink-urgent' : 'text-[var(--label-secondary)]'
        ]"
      >
        {{ longText }}
      </span>
    </div>

    <div class="mt-1 pl-[22px] flex items-center justify-between gap-x-2 gap-y-1 flex-wrap">
      <span class="text-[11.5px] text-[var(--label-secondary)] tabular-nums whitespace-nowrap">
        到期 {{ expiryText }}
      </span>
      <div class="flex items-center gap-0.5 -mr-1.5 flex-shrink-0">
        <button
          type="button"
          @click="store.copyAddress(mb.address)"
          class="temp-strip-btn"
          :title="`复制 ${mb.address}`"
        >
          <Copy class="w-3 h-3" />
          <span>复制</span>
        </button>
        <button
          type="button"
          @click="handleRenew"
          :disabled="isRenewing"
          class="temp-strip-btn"
          title="按默认时长续期"
        >
          <TimerReset :class="['w-3 h-3', { 'animate-pulse': isRenewing }]" />
          <span>{{ isRenewing ? '续期中' : '续期' }}</span>
        </button>
        <a href="/account#history" class="temp-strip-btn" title="在账户页查看历史临时邮箱">
          <span>历史</span>
          <ArrowUpRight class="w-3 h-3" />
        </a>
      </div>
    </div>
  </div>
</template>

<style scoped>
.temp-strip {
  background-color: var(--fill-quaternary);
}

.temp-strip--urgent {
  background-color: var(--temp-urgent-fill);
}

.temp-strip-btn {
  display: inline-flex;
  align-items: center;
  gap: 3px;
  height: 22px;
  padding: 0 6px;
  border-radius: 6px;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1;
  color: var(--apple-blue);
  white-space: nowrap;
  transition: background-color 120ms ease, opacity 120ms ease;
}

.temp-strip-btn:hover:not(:disabled) {
  background-color: var(--fill-hover);
}

.temp-strip-btn:disabled {
  opacity: 0.5;
  cursor: default;
}
</style>
