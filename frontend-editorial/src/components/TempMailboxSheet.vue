<script setup>
import { ref, computed, watch, nextTick, onBeforeUnmount } from 'vue'
import { useMailStore } from '../stores/mail'
import { X, Copy, Check, ArrowUpRight } from 'lucide-vue-next'
import {
  ttlPresets,
  defaultTtl,
  normalizeTag,
  formatExpiry,
  formatExpiryFromNow,
  formatTtl
} from '../utils/tempMailbox.js'

const store = useMailStore()

const domainId = ref(null)
const note = ref('')
const tagRaw = ref('')
const ttlChoice = ref(null) // preset hours | 'custom'
const customHours = ref('')
const isSubmitting = ref(false)
const errorMsg = ref('')
const created = ref(null)
const copied = ref(false)
const noteInputRef = ref(null)

const grants = computed(() => store.tempGrants || [])
const grant = computed(() => grants.value.find(g => g.domain_id === domainId.value) || grants.value[0] || null)
const isCustomMode = computed(() => grant.value?.prefix_mode === 'namespaced_custom')
const namespace = computed(() => grant.value?.namespace || store.authMe?.username || 'me')

const maxTtl = computed(() => Math.max(1, Number(store.adminCap?.max_temp_ttl_hours) || 720))
const presets = computed(() => ttlPresets(maxTtl.value))

const effectiveTtl = computed(() => {
  if (ttlChoice.value === 'custom') {
    const h = Math.round(Number(customHours.value))
    if (!Number.isFinite(h) || h <= 0) return null
    return Math.min(h, maxTtl.value)
  }
  return Number(ttlChoice.value) || null
})

const customClamped = computed(() => {
  if (ttlChoice.value !== 'custom') return false
  const h = Math.round(Number(customHours.value))
  return Number.isFinite(h) && h > maxTtl.value
})

const expiryPreview = computed(() =>
  effectiveTtl.value ? formatExpiryFromNow(effectiveTtl.value, store.nowTick) : ''
)

const cleanTag = computed(() => normalizeTag(tagRaw.value))
const tagTooShort = computed(() => isCustomMode.value && tagRaw.value.trim().length > 0 && cleanTag.value.length < 2)
const tagWasNormalized = computed(() => {
  const raw = tagRaw.value.trim().toLowerCase()
  return Boolean(raw) && raw !== cleanTag.value
})

const quota = computed(() => Number(store.tempUsage?.quota) || 0)
const used = computed(() => Number(store.tempUsage?.active_count) || 0)
const quotaExhausted = computed(() => quota.value > 0 && used.value >= quota.value)

const canSubmit = computed(() =>
  Boolean(grant.value) &&
  Boolean(effectiveTtl.value) &&
  !tagTooShort.value &&
  !quotaExhausted.value &&
  !isSubmitting.value
)

const resetForm = () => {
  const preset = store.tempModalPreset || {}
  const presetGrant = preset.domain_id ? grants.value.find(g => g.domain_id === preset.domain_id) : null
  domainId.value = (presetGrant || grants.value[0])?.domain_id ?? null
  note.value = preset.name || ''
  tagRaw.value = ''
  errorMsg.value = ''
  created.value = null
  copied.value = false
  isSubmitting.value = false
  const def = defaultTtl(store.adminCap)
  if (presets.value.some(p => p.hours === def)) {
    ttlChoice.value = def
    customHours.value = ''
  } else {
    ttlChoice.value = 'custom'
    customHours.value = String(def)
  }
}

const close = () => {
  store.closeTempModal()
}

const onKeydown = (e) => {
  if (e.key === 'Escape' && store.isTempModalOpen) {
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
      noteInputRef.value?.focus()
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

const pickCustom = () => {
  if (ttlChoice.value !== 'custom') {
    ttlChoice.value = 'custom'
    if (!customHours.value) customHours.value = String(Math.min(48, maxTtl.value))
  }
}

const clampCustom = () => {
  if (ttlChoice.value !== 'custom') return
  const h = Math.round(Number(customHours.value))
  if (!Number.isFinite(h) || h <= 0) {
    customHours.value = '1'
  } else if (h > maxTtl.value) {
    customHours.value = String(maxTtl.value)
  } else {
    customHours.value = String(h)
  }
}

const submit = async () => {
  if (!canSubmit.value) return
  isSubmitting.value = true
  errorMsg.value = ''
  try {
    const data = await store.createTempMailbox({
      domain_id: grant.value.domain_id,
      prefix: isCustomMode.value ? cleanTag.value : '',
      name: note.value,
      ttl_hours: effectiveTtl.value
    })
    created.value = data
  } catch (err) {
    errorMsg.value = err?.message || '创建临时邮箱失败'
  } finally {
    isSubmitting.value = false
  }
}

const copyCreated = async () => {
  if (!created.value?.address) return
  const ok = await store.copyAddress(created.value.address)
  copied.value = ok
}

const createAnother = () => {
  resetForm()
  nextTick(() => noteInputRef.value?.focus())
}
</script>

<template>
  <Transition name="folio-fade">
    <div
      v-if="store.isTempModalOpen"
      class="fixed inset-0 ed-backdrop z-50 flex items-end sm:items-center justify-center p-0 sm:p-4"
      @click.self="close"
    >
      <div
        class="ed-folio-modal ed-temp-sheet w-full sm:max-w-[520px] max-h-[92dvh] flex flex-col overflow-hidden"
        role="dialog"
        aria-modal="true"
        aria-labelledby="temp-sheet-title"
      >
        <!-- Letterhead -->
        <header class="px-4 sm:px-6 pt-4 pb-3 bg-[var(--bg-linen)] border-b border-[var(--rule-medium)] flex items-start justify-between gap-3 flex-shrink-0">
          <div class="min-w-0">
            <h3 id="temp-sheet-title" class="font-display text-[22px] leading-tight text-[var(--ink-primary)]">
              {{ created ? '临时邮箱已开好' : '新建临时邮箱' }}
            </h3>
            <p class="mt-0.5 font-serif italic text-[12.5px] leading-snug text-[var(--ink-muted)]">
              到期自动回收；地址与用途会留在账户页的历史记录里。
            </p>
          </div>
          <div class="flex items-center gap-3 flex-shrink-0 pt-1">
            <span
              v-if="quota > 0"
              :class="[
                'font-mono text-[11px] tabular-nums leading-none',
                quotaExhausted ? 'text-[var(--accent-vermilion)] font-semibold' : 'text-[var(--ink-muted)]'
              ]"
              :title="`已使用 ${used} / ${quota} 个临时邮箱名额`"
            >
              {{ used }}<span class="text-[var(--ink-faint)]"> / </span>{{ quota }}
            </span>
            <button
              type="button"
              @click="close"
              class="p-1 -m-1 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] transition"
              title="关闭 (Esc)"
            >
              <X class="w-4 h-4" />
            </button>
          </div>
        </header>

        <!-- Success state -->
        <div v-if="created" class="flex-1 overflow-y-auto overscroll-contain px-4 sm:px-6 py-6 bg-[var(--bg-salon)]">
          <p class="font-serif italic text-[13px] text-[var(--ink-muted)]">
            {{ created.name || '未填写用途' }}
          </p>
          <p
            class="mt-2 font-mono text-[17px] sm:text-[19px] leading-snug text-[var(--ink-primary)] break-all select-all"
          >
            {{ created.address }}
          </p>
          <div class="ed-double-rule mt-4" />
          <p class="mt-3 text-[12.5px] leading-relaxed text-[var(--ink-secondary)] tabular-nums">
            {{ formatExpiry(created.expires_at) }} 到期。已为你选中这个邮箱，来信会直接出现在列表里。
          </p>

          <div class="mt-5 flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              @click="copyCreated"
              class="ed-btn-ink h-9 px-4 text-[13px] font-medium inline-flex items-center gap-2"
            >
              <Check v-if="copied" class="w-3.5 h-3.5" />
              <Copy v-else class="w-3.5 h-3.5" />
              <span>{{ copied ? '已复制' : '复制地址' }}</span>
            </button>
            <button type="button" @click="close" class="ed-btn-outline h-9 px-4 text-[13px]">
              完成
            </button>
            <button
              v-if="!quotaExhausted"
              type="button"
              @click="createAnother"
              class="ed-link text-[12.5px] ml-1"
            >
              再建一个
            </button>
          </div>
        </div>

        <!-- Form -->
        <form
          v-else
          class="flex-1 overflow-y-auto overscroll-contain bg-[var(--bg-salon)]"
          @submit.prevent="submit"
        >
          <!-- Domain -->
          <div class="ed-temp-row">
            <span class="ed-temp-label">域名</span>
            <div class="min-w-0">
              <p v-if="grants.length === 1" class="font-mono text-[13px] text-[var(--ink-primary)] truncate py-1">
                @{{ grants[0].domain_name }}
              </p>
              <div v-else class="flex flex-wrap gap-x-4 gap-y-1.5 py-0.5" role="radiogroup" aria-label="选择域名">
                <button
                  v-for="g in grants"
                  :key="g.domain_id"
                  type="button"
                  role="radio"
                  :aria-checked="grant?.domain_id === g.domain_id"
                  @click="domainId = g.domain_id"
                  :class="['ed-temp-choice font-mono text-[12.5px] max-w-full truncate', grant?.domain_id === g.domain_id ? 'is-on' : '']"
                >
                  @{{ g.domain_name }}
                </button>
              </div>
            </div>
          </div>

          <!-- Purpose note -->
          <div class="ed-temp-row">
            <label for="temp-note" class="ed-temp-label">用途</label>
            <div class="min-w-0">
              <input
                id="temp-note"
                ref="noteInputRef"
                v-model="note"
                type="text"
                maxlength="80"
                autocomplete="off"
                placeholder="注册 Cursor，便于日后找回"
                class="ed-temp-input font-serif text-[15px]"
              />
            </div>
          </div>

          <!-- Address -->
          <div class="ed-temp-row">
            <span class="ed-temp-label">地址</span>
            <div class="min-w-0">
              <template v-if="isCustomMode">
                <div class="flex items-baseline gap-1 min-w-0">
                  <span class="font-mono text-[13px] text-[var(--ink-muted)] flex-shrink-0">{{ namespace }}-</span>
                  <input
                    v-model="tagRaw"
                    type="text"
                    maxlength="32"
                    autocomplete="off"
                    autocapitalize="off"
                    spellcheck="false"
                    placeholder="标签，如 cursor（可留空）"
                    aria-label="自定义标签"
                    class="ed-temp-input font-mono text-[13px] flex-1 min-w-0"
                  />
                </div>
                <p class="mt-2 font-mono text-[12.5px] leading-snug text-[var(--ink-secondary)] break-all">
                  <span>{{ namespace }}-</span><span v-if="cleanTag" class="text-[var(--ink-primary)] font-medium">{{ cleanTag }}</span><span v-else class="font-serif italic text-[var(--ink-muted)]">随机</span><span>-</span><span class="text-[var(--ink-faint)]">xxxx</span><span>@{{ grant?.domain_name }}</span>
                </p>
                <p class="ed-temp-note">
                  <template v-if="tagTooShort">标签至少需要 2 位字母或数字。</template>
                  <template v-else-if="tagWasNormalized">已按规则整理为「{{ cleanTag || '随机' }}」：仅保留小写字母、数字、- 与 _。</template>
                  <template v-else>末尾 4 位由系统随机生成，避免与他人撞车。</template>
                </p>
              </template>
              <template v-else>
                <p class="font-mono text-[13.5px] leading-snug text-[var(--ink-primary)] break-all py-1">
                  <span>t-</span><span class="text-[var(--ink-faint)] tracking-[0.08em]">••••••••••</span><span class="text-[var(--ink-secondary)]">@{{ grant?.domain_name }}</span>
                </p>
                <p class="ed-temp-note">此域名只发放随机前缀，地址不可被猜中；用途请写在上一栏。</p>
              </template>
            </div>
          </div>

          <!-- TTL -->
          <div class="ed-temp-row">
            <span class="ed-temp-label">有效期</span>
            <div class="min-w-0">
              <div class="flex flex-wrap items-baseline gap-x-4 gap-y-1.5 py-0.5" role="radiogroup" aria-label="有效期">
                <button
                  v-for="p in presets"
                  :key="p.hours"
                  type="button"
                  role="radio"
                  :aria-checked="ttlChoice === p.hours"
                  @click="ttlChoice = p.hours"
                  :class="['ed-temp-choice text-[13px] tabular-nums', ttlChoice === p.hours ? 'is-on' : '']"
                >
                  {{ p.label }}
                </button>
                <button
                  type="button"
                  role="radio"
                  :aria-checked="ttlChoice === 'custom'"
                  @click="pickCustom"
                  :class="['ed-temp-choice text-[13px]', ttlChoice === 'custom' ? 'is-on' : '']"
                >
                  自定义
                </button>
              </div>

              <div v-if="ttlChoice === 'custom'" class="mt-2.5 flex items-baseline gap-2">
                <input
                  v-model="customHours"
                  type="number"
                  inputmode="numeric"
                  min="1"
                  :max="maxTtl"
                  step="1"
                  aria-label="自定义小时数"
                  @blur="clampCustom"
                  class="ed-temp-input font-mono text-[13px] tabular-nums w-20"
                />
                <span class="text-[12.5px] text-[var(--ink-secondary)]">小时</span>
                <span class="text-[11.5px] text-[var(--ink-muted)] tabular-nums">最长 {{ formatTtl(maxTtl) }}</span>
              </div>

              <p class="ed-temp-note tabular-nums">
                <template v-if="expiryPreview">
                  将于 <span class="text-[var(--ink-primary)]">{{ expiryPreview }}</span> 到期<template v-if="customClamped">（已按上限 {{ formatTtl(maxTtl) }} 计算）</template>，到期前可随时续期。
                </template>
                <template v-else>请输入有效的小时数。</template>
              </p>
            </div>
          </div>

          <p
            v-if="quotaExhausted"
            class="mx-4 sm:mx-6 mt-1 mb-3 pl-3 border-l-2 border-[var(--accent-vermilion)] text-[12.5px] leading-relaxed text-[var(--ink-secondary)]"
          >
            名额已用完（{{ used }} / {{ quota }}）。到
            <a href="/account#history" class="ed-link inline-flex items-center gap-0.5">账户页<ArrowUpRight class="w-3 h-3" /></a>
            结束不用的临时邮箱后再来。
          </p>
          <p
            v-if="errorMsg"
            class="mx-4 sm:mx-6 mt-1 mb-3 pl-3 border-l-2 border-[var(--accent-vermilion)] text-[12.5px] leading-relaxed text-[var(--accent-vermilion)] break-words"
            role="alert"
          >
            {{ errorMsg }}
          </p>

          <button type="submit" class="sr-only" tabindex="-1" aria-hidden="true">创建</button>
        </form>

        <!-- Colophon footer -->
        <footer
          v-if="!created"
          class="px-4 sm:px-6 pt-3 pb-safe-footer border-t border-[var(--rule-medium)] bg-[var(--bg-linen)] flex items-center justify-between gap-3 flex-shrink-0"
        >
          <span class="hidden sm:flex items-center gap-1.5 text-[11px] text-[var(--ink-muted)]">
            <kbd class="ed-kbd">Esc</kbd>
            <span>关闭</span>
          </span>
          <div class="flex items-center gap-2 ml-auto">
            <button type="button" @click="close" class="ed-btn-outline px-3.5 py-1.5 text-[12.5px]">
              取消
            </button>
            <button
              type="button"
              @click="submit"
              :disabled="!canSubmit"
              class="ed-btn-ink px-4 py-1.5 text-[12.5px] font-medium disabled:opacity-40"
            >
              {{ isSubmitting ? '正在开通…' : '创建临时邮箱' }}
            </button>
          </div>
        </footer>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.ed-temp-row {
  display: grid;
  grid-template-columns: 4.5rem minmax(0, 1fr);
  column-gap: 1rem;
  align-items: baseline;
  padding: 0.875rem 1.5rem;
  border-bottom: 1px solid var(--rule-faint);
}

.ed-temp-label {
  font-family: "Newsreader", "Noto Serif SC", "Songti SC", Georgia, serif;
  font-style: italic;
  font-size: 13px;
  line-height: 1.4;
  color: var(--ink-muted);
}

.ed-temp-input {
  width: 100%;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--rule-medium);
  border-radius: 0;
  padding: 0.3rem 0;
  line-height: 1.4;
  color: var(--ink-primary);
  outline: none;
  transition: border-color 140ms ease;
}

.ed-temp-input::placeholder {
  color: var(--ink-faint);
}

.ed-temp-input:focus {
  border-bottom-color: var(--ink-primary);
}

.ed-temp-input[type="number"] {
  width: 5rem;
  -moz-appearance: textfield;
  appearance: textfield;
}

.ed-temp-input[type="number"]::-webkit-outer-spin-button,
.ed-temp-input[type="number"]::-webkit-inner-spin-button {
  -webkit-appearance: none;
  margin: 0;
}

.ed-temp-choice {
  position: relative;
  padding: 0.125rem 0;
  line-height: 1.4;
  color: var(--ink-secondary);
  border-bottom: 1.5px solid transparent;
  transition: color 140ms ease, border-color 140ms ease;
}

.ed-temp-choice:hover {
  color: var(--ink-primary);
  border-bottom-color: var(--rule-medium);
}

.ed-temp-choice.is-on {
  color: var(--ink-primary);
  font-weight: 600;
  border-bottom-color: var(--accent-vermilion);
}

.ed-temp-note {
  margin-top: 0.4rem;
  font-size: 11.5px;
  line-height: 1.55;
  color: var(--ink-muted);
}

@media (max-width: 639px) {
  .ed-temp-row {
    grid-template-columns: minmax(0, 1fr);
    row-gap: 0.25rem;
    padding: 0.75rem 1rem;
  }

  .ed-temp-sheet {
    border-radius: 2px 2px 0 0;
  }
}
</style>
