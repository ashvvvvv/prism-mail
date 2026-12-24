<script setup>
import { computed, ref } from 'vue'
import { useMailStore } from '../stores/mail'
import { Copy, Check, RefreshCw, History, Timer } from 'lucide-vue-next'
import { remainingInfo, remainingLong, formatExpiry, formatTtl } from '../utils/tempMailbox.js'

const store = useMailStore()
const copied = ref(false)
let copiedTimer = null

const mb = computed(() => {
  const m = store.currentMailbox
  return m && m.is_temp ? m : null
})

const info = computed(() => (mb.value ? remainingInfo(mb.value.expires_at, store.nowTick) : null))
const longLeft = computed(() => (mb.value ? remainingLong(mb.value.expires_at, store.nowTick) : ''))
const expiry = computed(() => (mb.value ? formatExpiry(mb.value.expires_at) : ''))
const note = computed(() => {
  const m = mb.value
  if (!m) return ''
  return m.name && m.name !== m.prefix && m.name !== m.address ? m.name : ''
})
const renewHours = computed(() => {
  const cap = store.adminCap || {}
  const max = Number(cap.max_temp_ttl_hours) || 720
  return Math.min(Number(cap.default_temp_ttl_hours) || 168, max)
})
const renewing = computed(() => mb.value && store.renewingMailboxId === mb.value.id)

const copy = async () => {
  if (!mb.value) return
  const ok = await store.copyAddress(mb.value.address)
  if (ok) {
    copied.value = true
    clearTimeout(copiedTimer)
    copiedTimer = setTimeout(() => (copied.value = false), 1600)
  }
}

const renew = async () => {
  if (!mb.value) return
  try {
    await store.renewTempMailbox(mb.value.id, renewHours.value)
  } catch {}
}
</script>

<template>
  <Transition name="strip">
    <div v-if="mb" class="tcs" :class="{ 'is-urgent': info?.urgent }">
      <div class="flex items-start gap-2.5 min-w-0">
        <span class="tcs-icon" aria-hidden="true">
          <Timer class="w-3.5 h-3.5" />
        </span>
        <div class="min-w-0 flex-1">
          <div class="flex items-baseline gap-2 min-w-0">
            <span class="text-[12.5px] font-medium text-[var(--text-primary)] truncate min-w-0">
              {{ note || '临时邮箱' }}
            </span>
            <span class="tcs-left tabular-nums flex-shrink-0">{{ longLeft }}</span>
          </div>
          <div class="mt-0.5 text-[11px] leading-[1.4] text-[var(--text-muted)] flex items-center gap-1.5 min-w-0">
            <span class="font-mono truncate min-w-0" :title="mb.address">{{ mb.address }}</span>
            <span class="flex-shrink-0 text-[var(--text-faint)]">·</span>
            <span class="tabular-nums flex-shrink-0 whitespace-nowrap">{{ expiry }} 到期</span>
          </div>
        </div>
      </div>
      <div class="tcs-actions">
        <button type="button" class="tcs-btn" @click="copy" :title="`复制 ${mb.address}`">
          <Check v-if="copied" class="w-3 h-3 text-[var(--accent-emerald)]" />
          <Copy v-else class="w-3 h-3" />
          <span>{{ copied ? '已复制' : '复制地址' }}</span>
        </button>
        <button
          type="button"
          class="tcs-btn is-primary"
          @click="renew"
          :disabled="renewing"
          :title="`从现在起续期 ${formatTtl(renewHours)}`"
        >
          <RefreshCw :class="['w-3 h-3', { 'animate-spin': renewing }]" />
          <span class="tabular-nums">续期 {{ formatTtl(renewHours) }}</span>
        </button>
        <a href="/account#history" class="tcs-btn is-ghost" title="在账户页查看历史临时邮箱">
          <History class="w-3 h-3" />
          <span>历史</span>
        </a>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.tcs {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 10px 16px 10px 14px;
  border-bottom: 1px solid var(--border-hairline);
  background: var(--bg-subtle);
  position: relative;
}
.tcs::before {
  content: '';
  position: absolute;
  left: 0;
  top: 10px;
  bottom: 10px;
  width: 2px;
  border-radius: 0 2px 2px 0;
  background: var(--text-faint);
}
.tcs.is-urgent::before {
  background: var(--accent-amber);
}
.tcs-icon {
  margin-top: 1px;
  width: 22px;
  height: 22px;
  flex-shrink: 0;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  color: var(--text-secondary);
  background: var(--bg-active);
}
.tcs.is-urgent .tcs-icon {
  color: var(--accent-amber);
  background: color-mix(in srgb, var(--accent-amber) 14%, transparent);
}
.tcs-left {
  font-size: 11px;
  line-height: 1.2;
  color: var(--text-muted);
}
.tcs.is-urgent .tcs-left {
  color: var(--accent-amber);
  font-weight: 500;
}
.tcs-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  padding-left: 32px;
  flex-wrap: wrap;
}
.tcs-btn {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  height: 24px;
  padding: 0 8px;
  border-radius: 7px;
  font-size: 11.5px;
  line-height: 1;
  white-space: nowrap;
  color: var(--text-secondary);
  background: var(--bg-input);
  box-shadow: inset 0 0 0 1px var(--border-hairline);
  transition: all 140ms ease;
}
.tcs-btn:hover:not(:disabled) {
  color: var(--text-primary);
  background: var(--bg-hover);
}
.tcs-btn:disabled {
  opacity: 0.6;
  cursor: progress;
}
.tcs-btn.is-primary {
  color: var(--text-primary);
  font-weight: 500;
}
.tcs.is-urgent .tcs-btn.is-primary {
  color: var(--btn-primary-text);
  background: var(--accent-amber);
  box-shadow: none;
}
.tcs-btn.is-ghost {
  background: transparent;
  box-shadow: none;
  color: var(--text-muted);
  margin-left: auto;
}
.tcs-btn.is-ghost:hover {
  color: var(--text-primary);
}
.strip-enter-active,
.strip-leave-active {
  transition: opacity 160ms ease, transform 160ms cubic-bezier(0.16, 1, 0.3, 1);
}
.strip-enter-from,
.strip-leave-to {
  opacity: 0;
  transform: translateY(-4px);
}
@media (max-width: 640px) {
  .tcs-btn {
    height: 30px;
    padding: 0 10px;
  }
}
</style>
