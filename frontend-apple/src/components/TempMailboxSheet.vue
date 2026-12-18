<script setup>
import { ref, computed, watch, nextTick, onBeforeUnmount } from 'vue'
import { useMailStore } from '../stores/mail'
import {
  addressPreview,
  ttlPresets,
  defaultTtl,
  normalizeTag,
  formatExpiryFromNow,
  formatExpiry,
  formatTtl,
  remainingLong
} from '../utils/tempMailbox.js'
import { X, Copy, Check, ChevronsUpDown, CheckCircle2, ArrowUpRight } from 'lucide-vue-next'

const store = useMailStore()

const domainId = ref(null)
const name = ref('')
const tag = ref('')
const adminPrefix = ref('')
const ttlChoice = ref(168) // preset hours | 'custom'
const customHours = ref('')
const submitting = ref(false)
const errorMsg = ref('')
const created = ref(null)
const copied = ref(false)
const nameInputRef = ref(null)

const grants = computed(() => store.tempGrants || [])
const grant = computed(
  () => grants.value.find(g => g.domain_id === domainId.value) || grants.value[0] || null
)

// 'admin' (free full prefix), 'namespaced_custom' (tag), 'random_only'
const prefixMode = computed(() => {
  if (store.isAdmin) return 'admin'
  return grant.value?.prefix_mode === 'namespaced_custom' ? 'namespaced_custom' : 'random_only'
})

const preview = computed(() => {
  if (prefixMode.value === 'admin') {
    const custom = adminPrefix.value.trim().toLowerCase()
    if (custom) return { head: custom, mask: '', domain: grant.value?.domain_name || '' }
    return { head: 't-', mask: '••••••••••', domain: grant.value?.domain_name || '' }
  }
  const base = addressPreview(grant.value, tag.value)
  // namespaced without a tag: show {ns}-随机-•••• so the shape matches the spec preview
  if (base.mode === 'namespaced_custom' && !base.tag) return { ...base, mask: '••••' }
  return base
})

const namespace = computed(() => grant.value?.namespace || 'me')
const cleanTag = computed(() => normalizeTag(tag.value))
const tagTooShort = computed(
  () => prefixMode.value === 'namespaced_custom' && tag.value.trim() !== '' && cleanTag.value.length < 2
)

const maxHours = computed(() => Math.max(1, Number(store.adminCap?.max_temp_ttl_hours) || 720))
const presets = computed(() => ttlPresets(maxHours.value))

const effectiveHours = computed(() => {
  if (ttlChoice.value === 'custom') {
    const h = Math.floor(Number(customHours.value))
    if (!Number.isFinite(h) || h <= 0) return null
    return Math.min(h, maxHours.value)
  }
  return Number(ttlChoice.value) || null
})
const customClamped = computed(
  () => ttlChoice.value === 'custom' && Number(customHours.value) > maxHours.value
)
const expiryPreview = computed(() =>
  effectiveHours.value ? formatExpiryFromNow(effectiveHours.value, store.nowTick) : ''
)

const quota = computed(() => Number(store.tempUsage?.quota) || 0)
const used = computed(() => Number(store.tempUsage?.active_count) || 0)
const quotaKnown = computed(() => Boolean(store.authMe))
const quotaFull = computed(() => quotaKnown.value && used.value >= quota.value)
const quotaLow = computed(() => quotaKnown.value && !quotaFull.value && quota.value - used.value <= 1)

const canSubmit = computed(
  () =>
    !submitting.value &&
    Boolean(grant.value) &&
    Boolean(effectiveHours.value) &&
    !tagTooShort.value &&
    !quotaFull.value
)

const createdRemaining = computed(() =>
  created.value ? remainingLong(created.value.expires_at, store.nowTick) : ''
)

const resetForm = () => {
  const preset = store.tempModalPreset || {}
  const firstGrant = grants.value.find(g => g.domain_id === preset.domain_id) || grants.value[0] || null
  domainId.value = firstGrant ? firstGrant.domain_id : null
  name.value = preset.name || ''
  tag.value = ''
  adminPrefix.value = ''
  const def = defaultTtl(store.adminCap)
  if (presets.value.some(p => p.hours === def)) {
    ttlChoice.value = def
    customHours.value = ''
  } else {
    ttlChoice.value = 'custom'
    customHours.value = String(def)
  }
  errorMsg.value = ''
  created.value = null
  copied.value = false
  submitting.value = false
}

const close = () => {
  store.closeTempModal()
}

const onKeydown = (e) => {
  if (e.key === 'Escape') {
    e.preventDefault()
    e.stopPropagation()
    close()
  }
}

watch(
  () => store.isTempModalOpen,
  async (open) => {
    if (open) {
      resetForm()
      window.addEventListener('keydown', onKeydown, true)
      await nextTick()
      if (window.innerWidth >= 640) nameInputRef.value?.focus()
    } else {
      window.removeEventListener('keydown', onKeydown, true)
    }
  }
)

onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown, true)
})

watch(domainId, () => {
  errorMsg.value = ''
})

const selectCustom = () => {
  if (ttlChoice.value !== 'custom') {
    ttlChoice.value = 'custom'
    if (!customHours.value) customHours.value = String(Math.min(48, maxHours.value))
  }
}

const clampCustom = () => {
  const h = Math.floor(Number(customHours.value))
  if (!Number.isFinite(h) || h <= 0) {
    customHours.value = ''
    return
  }
  customHours.value = String(Math.min(h, maxHours.value))
}

const humanizeError = (msg) => String(msg || '创建失败').replace(/^[A-Z_]+:\s*/, '')

const submit = async () => {
  if (!canSubmit.value) return
  submitting.value = true
  errorMsg.value = ''
  try {
    const payload = {
      domain_id: grant.value.domain_id,
      name: name.value,
      ttl_hours: effectiveHours.value
    }
    if (prefixMode.value === 'admin' && adminPrefix.value.trim()) {
      payload.prefix = adminPrefix.value.trim()
    } else if (prefixMode.value === 'namespaced_custom' && cleanTag.value) {
      payload.prefix = cleanTag.value
    }
    const data = await store.createTempMailbox(payload)
    created.value = data
    copied.value = false
  } catch (err) {
    errorMsg.value = humanizeError(err?.message)
  } finally {
    submitting.value = false
  }
}

const copyCreated = async () => {
  if (!created.value?.address) return
  const ok = await store.copyAddress(created.value.address)
  copied.value = ok
}

const createAnother = async () => {
  const keepDomain = domainId.value
  resetForm()
  domainId.value = keepDomain
  await nextTick()
  nameInputRef.value?.focus()
}
</script>

<template>
  <Teleport to="body">
    <Transition name="backdrop-fade">
      <div
        v-if="store.isTempModalOpen"
        class="fixed inset-0 mac-backdrop z-[70]"
        @click="close"
      />
    </Transition>

    <Transition name="temp-sheet">
      <div
        v-if="store.isTempModalOpen"
        class="temp-sheet-wrap fixed inset-x-0 bottom-0 top-auto sm:top-[60px] sm:bottom-auto z-[71] flex justify-center pointer-events-none"
      >
        <section
          role="dialog"
          aria-modal="true"
          aria-labelledby="temp-sheet-title"
          class="temp-sheet mac-sheet pointer-events-auto w-full sm:w-[452px] sm:max-w-[calc(100vw-24px)] flex flex-col overflow-hidden select-none"
        >
          <!-- Title bar -->
          <header class="flex items-start justify-between gap-3 px-4 pt-4 pb-3 flex-shrink-0">
            <div class="min-w-0">
              <h2 id="temp-sheet-title" class="text-[15px] font-semibold text-[var(--label-primary)] tracking-[-0.012em] leading-[1.3]">
                {{ created ? '临时邮箱已就绪' : '新建临时邮箱' }}
              </h2>
              <p class="text-[12px] text-[var(--label-secondary)] leading-[1.4] mt-0.5">
                {{ created ? '新地址已在边栏选中，收到的邮件会出现在这里。' : '用于注册与验证，到期自动回收。' }}
              </p>
            </div>
            <div class="flex items-center gap-2 flex-shrink-0">
              <span
                v-if="quotaKnown && !created"
                :class="[
                  'h-[22px] px-2 rounded-full text-[11px] font-medium tabular-nums inline-flex items-center',
                  quotaFull
                    ? 'bg-[var(--apple-red)]/12 text-[var(--apple-red)]'
                    : quotaLow
                      ? 'temp-tone-urgent'
                      : 'bg-[var(--fill-tertiary)] text-[var(--label-secondary)]'
                ]"
                :title="`活跃临时邮箱 ${used} / ${quota}`"
              >
                已用 {{ used }}/{{ quota }}
              </span>
              <button
                type="button"
                @click="close"
                class="w-[26px] h-[26px] rounded-full bg-[var(--fill-tertiary)] hover:bg-[var(--fill-secondary)] flex items-center justify-center text-[var(--label-secondary)] transition"
                title="关闭 (Esc)"
              >
                <X class="w-3.5 h-3.5" />
              </button>
            </div>
          </header>

          <!-- Scrollable body -->
          <div class="temp-sheet-body flex-1 min-h-0 overflow-y-auto px-3 pb-3">
            <!-- ============ Success state ============ -->
            <div v-if="created" class="space-y-3">
              <div class="rounded-[8px] bg-[var(--fill-quaternary)] px-3.5 py-4 flex flex-col items-center text-center gap-2.5">
                <CheckCircle2 class="w-8 h-8 text-[var(--apple-green)] stroke-[1.75]" />
                <p class="font-mono text-[15px] sm:text-[16px] font-medium text-[var(--label-primary)] break-all select-text leading-[1.35]">
                  {{ created.address }}
                </p>
                <button
                  type="button"
                  @click="copyCreated"
                  :class="[
                    'h-[32px] px-4 rounded-[8px] text-[13px] font-medium inline-flex items-center gap-1.5',
                    copied ? 'mac-btn-secondary text-[var(--apple-green)]' : 'mac-btn-blue'
                  ]"
                >
                  <Check v-if="copied" class="w-3.5 h-3.5" />
                  <Copy v-else class="w-3.5 h-3.5" />
                  <span>{{ copied ? '已复制到剪贴板' : '复制地址' }}</span>
                </button>
              </div>

              <dl class="temp-form-group text-[12.5px]">
                <div v-if="created.name" class="temp-row">
                  <dt class="temp-row-label">备注</dt>
                  <dd class="min-w-0 flex-1 text-right truncate text-[var(--label-primary)]">{{ created.name }}</dd>
                </div>
                <div class="temp-row">
                  <dt class="temp-row-label">到期</dt>
                  <dd class="min-w-0 flex-1 text-right tabular-nums text-[var(--label-primary)]">
                    <span>{{ formatExpiry(created.expires_at) }}</span>
                    <span class="text-[var(--label-secondary)]"> · {{ createdRemaining }}</span>
                  </dd>
                </div>
              </dl>

              <a
                href="/account#history"
                class="inline-flex items-center gap-0.5 px-1 text-[12px] text-[var(--apple-blue)] hover:opacity-80 transition"
              >
                <span>在账户页查看历史临时邮箱</span>
                <ArrowUpRight class="w-3 h-3" />
              </a>
            </div>

            <!-- ============ Create form ============ -->
            <form v-else class="space-y-3" @submit.prevent="submit">
              <!-- Live address preview -->
              <div class="rounded-[8px] bg-[var(--fill-quaternary)] px-3.5 py-3">
                <p class="font-mono text-[14px] sm:text-[14.5px] leading-[1.4] break-all">
                  <span class="text-[var(--label-primary)] font-medium">{{ preview.head }}</span>
                  <span
                    v-if="prefixMode === 'namespaced_custom' && !cleanTag"
                    class="text-[var(--label-tertiary)]"
                  >随机-</span>
                  <span class="text-[var(--label-tertiary)] tracking-[0.04em]">{{ preview.mask }}</span>
                  <span class="text-[var(--label-secondary)]">@{{ preview.domain }}</span>
                </p>
                <p class="text-[11.5px] text-[var(--label-secondary)] leading-[1.45] mt-1.5">
                  <template v-if="prefixMode === 'random_only'">
                    此域名只分配随机前缀，地址在创建时生成；用途请写在备注里，日后按备注找回。
                  </template>
                  <template v-else-if="prefixMode === 'namespaced_custom'">
                    前缀由命名空间 <span class="font-mono text-[var(--label-primary)]">{{ namespace }}</span> + 你的标签组成，末尾附 4 位随机后缀防撞。
                  </template>
                  <template v-else>
                    管理员可指定完整前缀；留空则自动生成随机前缀。
                  </template>
                </p>
              </div>

              <!-- Grouped form rows -->
              <div class="temp-form-group">
                <!-- Domain -->
                <label class="temp-row">
                  <span class="temp-row-label">域名</span>
                  <span v-if="grants.length <= 1" class="min-w-0 flex-1 text-right font-mono text-[12.5px] text-[var(--label-primary)] truncate">
                    @{{ grant?.domain_name }}
                  </span>
                  <span v-else class="relative min-w-0 flex-1 flex justify-end">
                    <select
                      v-model="domainId"
                      class="temp-select min-w-0 max-w-full appearance-none bg-transparent pr-5 text-right font-mono text-[12.5px] text-[var(--label-primary)] focus:outline-none cursor-pointer truncate"
                    >
                      <option v-for="g in grants" :key="g.domain_id" :value="g.domain_id">@{{ g.domain_name }}</option>
                    </select>
                    <ChevronsUpDown class="w-3.5 h-3.5 text-[var(--label-secondary)] absolute right-0 top-1/2 -translate-y-1/2 pointer-events-none" />
                  </span>
                </label>

                <!-- Note -->
                <label class="temp-row">
                  <span class="temp-row-label">备注</span>
                  <input
                    ref="nameInputRef"
                    v-model="name"
                    type="text"
                    maxlength="60"
                    enterkeyhint="done"
                    placeholder="注册 Cursor，便于日后找回"
                    class="temp-input min-w-0 flex-1 text-right"
                  />
                </label>

                <!-- Prefix: namespaced tag -->
                <label v-if="prefixMode === 'namespaced_custom'" class="temp-row">
                  <span class="temp-row-label">标签</span>
                  <input
                    v-model="tag"
                    type="text"
                    maxlength="24"
                    autocapitalize="off"
                    autocomplete="off"
                    spellcheck="false"
                    placeholder="可选，如 cursor"
                    class="temp-input min-w-0 flex-1 text-right font-mono"
                  />
                </label>

                <!-- Prefix: admin full prefix -->
                <label v-else-if="prefixMode === 'admin'" class="temp-row">
                  <span class="temp-row-label">前缀</span>
                  <input
                    v-model="adminPrefix"
                    type="text"
                    maxlength="48"
                    autocapitalize="off"
                    autocomplete="off"
                    spellcheck="false"
                    placeholder="可选，留空随机"
                    class="temp-input min-w-0 flex-1 text-right font-mono"
                  />
                </label>

                <!-- TTL -->
                <div class="temp-row temp-row--stack">
                  <div class="flex items-center justify-between gap-2 w-full">
                    <span class="temp-row-label">有效期</span>
                    <span class="text-[11.5px] text-[var(--label-secondary)] tabular-nums">最长 {{ formatTtl(maxHours) }}</span>
                  </div>
                  <div class="mac-segmented inline-flex w-full h-[28px]" role="radiogroup" aria-label="有效期">
                    <button
                      v-for="p in presets"
                      :key="p.hours"
                      type="button"
                      role="radio"
                      :aria-checked="ttlChoice === p.hours"
                      @click="ttlChoice = p.hours"
                      :class="['temp-seg', ttlChoice === p.hours ? 'temp-seg--on' : '']"
                    >
                      <span class="tabular-nums">{{ p.label }}</span>
                    </button>
                    <button
                      type="button"
                      role="radio"
                      :aria-checked="ttlChoice === 'custom'"
                      @click="selectCustom"
                      :class="['temp-seg', ttlChoice === 'custom' ? 'temp-seg--on' : '']"
                    >
                      自定义
                    </button>
                  </div>
                  <div v-if="ttlChoice === 'custom'" class="flex items-center gap-2 w-full">
                    <input
                      v-model="customHours"
                      type="number"
                      inputmode="numeric"
                      min="1"
                      :max="maxHours"
                      step="1"
                      @blur="clampCustom"
                      class="temp-number w-[84px] h-[28px] px-2 rounded-[6px] bg-[var(--bg-input-solid)] text-[13px] tabular-nums text-[var(--label-primary)] focus:outline-none focus:ring-2 focus:ring-[var(--apple-blue)]/35"
                      aria-label="自定义小时数"
                    />
                    <span class="text-[12.5px] text-[var(--label-secondary)]">小时</span>
                    <span v-if="customClamped" class="text-[11.5px] temp-ink-urgent ml-auto">已按上限 {{ maxHours }} 小时计算</span>
                  </div>
                </div>
              </div>

              <!-- Resulting expiry + inline validation -->
              <div class="px-1 space-y-1 text-[12px] leading-[1.45]">
                <p v-if="expiryPreview" class="text-[var(--label-secondary)] tabular-nums">
                  将于 <span class="text-[var(--label-primary)] font-medium">{{ expiryPreview }}</span> 到期，期间可随时续期。
                </p>
                <p v-if="tagTooShort" class="temp-ink-urgent">标签至少需要 2 位字母或数字。</p>
                <p v-if="quotaFull" class="text-[var(--apple-red)]">
                  活跃临时邮箱已达上限，请先删除不再使用的临时邮箱。
                </p>
                <p v-if="errorMsg" class="text-[var(--apple-red)]" role="alert">{{ errorMsg }}</p>
              </div>
            </form>
          </div>

          <!-- Footer -->
          <footer class="temp-sheet-foot flex items-center justify-end gap-2 px-3 pt-2.5 flex-shrink-0 mac-hairline-t">
            <template v-if="created">
              <button
                type="button"
                @click="createAnother"
                class="mac-btn-secondary h-[32px] px-3.5 rounded-[8px] text-[13px] font-medium"
              >
                再建一个
              </button>
              <button
                type="button"
                @click="close"
                class="mac-btn-blue h-[32px] px-5 rounded-[8px] text-[13px] font-medium"
              >
                完成
              </button>
            </template>
            <template v-else>
              <button
                type="button"
                @click="close"
                class="mac-btn-secondary h-[32px] px-3.5 rounded-[8px] text-[13px] font-medium"
              >
                取消
              </button>
              <button
                type="button"
                @click="submit"
                :disabled="!canSubmit"
                class="mac-btn-blue h-[32px] px-5 rounded-[8px] text-[13px] font-medium disabled:opacity-40"
              >
                {{ submitting ? '正在创建…' : '创建' }}
              </button>
            </template>
          </footer>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>

<style scoped>
.temp-sheet {
  border-radius: 20px 20px 0 0;
  max-height: 92dvh;
}

.temp-sheet-body {
  overscroll-behavior: contain;
}

.temp-sheet-foot {
  padding-bottom: calc(12px + env(safe-area-inset-bottom, 0px));
}

@media (min-width: 640px) {
  .temp-sheet {
    border-radius: 20px;
    max-height: calc(100dvh - 84px);
  }
  .temp-sheet-foot {
    padding-bottom: 12px;
  }
}

.temp-form-group {
  border-radius: 8px;
  background-color: var(--fill-quaternary);
}

.temp-row {
  display: flex;
  align-items: center;
  gap: 12px;
  min-height: 40px;
  padding: 6px 12px;
  position: relative;
}

.temp-row + .temp-row::before {
  content: '';
  position: absolute;
  top: 0;
  left: 12px;
  right: 0;
  height: 0.5px;
  background-color: var(--separator);
}

.temp-row--stack {
  flex-direction: column;
  align-items: stretch;
  gap: 8px;
  padding-top: 10px;
  padding-bottom: 10px;
}

.temp-row-label {
  flex-shrink: 0;
  font-size: 13px;
  line-height: 1.3;
  color: var(--label-primary);
}

.temp-input {
  background: transparent;
  font-size: 13px;
  line-height: 1.3;
  color: var(--label-primary);
  outline: none;
  padding: 4px 0;
}

.temp-input::placeholder {
  color: var(--label-tertiary);
}

.temp-select {
  line-height: 1.3;
}

.temp-number::-webkit-inner-spin-button,
.temp-number::-webkit-outer-spin-button {
  opacity: 0.6;
}

.temp-seg {
  position: relative;
  z-index: 1;
  flex: 1 1 0;
  min-width: 0;
  height: 100%;
  border-radius: 6px;
  font-size: 12px;
  line-height: 1;
  color: var(--label-secondary);
  white-space: nowrap;
  transition: background-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.temp-seg:hover {
  color: var(--label-primary);
}

.temp-seg--on {
  background-color: var(--seg-thumb);
  box-shadow: var(--seg-thumb-shadow);
  color: var(--label-primary);
  font-weight: 500;
}

/* Sheet emerges from beneath the toolbar on desktop, rises from the bottom on phones */
.temp-sheet-enter-active,
.temp-sheet-leave-active {
  transition: transform 240ms cubic-bezier(0.2, 0.85, 0.25, 1), opacity 200ms ease;
}
.temp-sheet-enter-from,
.temp-sheet-leave-to {
  opacity: 0;
  transform: translateY(24px);
}

@media (min-width: 640px) {
  .temp-sheet-enter-from,
  .temp-sheet-leave-to {
    transform: translateY(-14px) scale(0.985);
  }
}

@media (max-width: 640px) {
  .temp-input,
  .temp-number,
  .temp-select {
    font-size: 16px !important;
  }
}
</style>
