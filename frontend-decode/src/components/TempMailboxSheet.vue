<script setup>
import GlyphField from './GlyphField.vue'
import { ref, computed, watch, nextTick, onMounted, onBeforeUnmount } from 'vue'
import { useMailStore } from '../stores/mail'
import { Shuffle, Tag, ArrowRight } from 'lucide-vue-next'
import { X, Check, Copy, Timer } from './pixelIcons'
import {
  addressPreview,
  ttlPresets,
  defaultTtl,
  formatExpiryFromNow,
  formatExpiry,
  formatTtl,
  normalizeTag
} from '../utils/tempMailbox.js'

const store = useMailStore()

const domainId = ref(null)
const tag = ref('')
const note = ref('')
const ttlChoice = ref(168) // number of hours or 'custom'
const customHours = ref('')
const submitting = ref(false)
const errorMsg = ref('')
const created = ref(null)
const copied = ref(false)
const noteInputRef = ref(null)
const tagInputRef = ref(null)

const grants = computed(() => store.tempGrants || [])
const grant = computed(() => grants.value.find(g => g.domain_id === domainId.value) || grants.value[0] || null)
const isCustomMode = computed(() => grant.value?.prefix_mode === 'namespaced_custom')
const preview = computed(() => addressPreview(grant.value, isCustomMode.value ? tag.value : ''))

const maxTtl = computed(() => Math.max(1, Number(store.adminCap?.max_temp_ttl_hours) || 720))
const presets = computed(() => ttlPresets(maxTtl.value))

const effectiveTtl = computed(() => {
  if (ttlChoice.value === 'custom') {
    const n = Math.floor(Number(customHours.value))
    if (!Number.isFinite(n) || n < 1) return null
    return Math.min(n, maxTtl.value)
  }
  return Number(ttlChoice.value) || null
})
const customClamped = computed(
  () => ttlChoice.value === 'custom' && Number(customHours.value) > maxTtl.value
)
const expiryPreview = computed(() => (effectiveTtl.value ? formatExpiryFromNow(effectiveTtl.value, store.nowTick) : ''))

const quota = computed(() => Number(store.tempUsage?.quota) || 0)
const used = computed(() => Number(store.tempUsage?.active_count) || 0)
const quotaFull = computed(() => quota.value > 0 && used.value >= quota.value)

const tagRaw = computed(() => tag.value.trim())
const tagInvalid = computed(() => isCustomMode.value && tagRaw.value.length > 0 && normalizeTag(tagRaw.value).length < 2)

const canSubmit = computed(
  () => !submitting.value && Boolean(grant.value) && Boolean(effectiveTtl.value) && !quotaFull.value && !tagInvalid.value
)

const resetForm = () => {
  const preset = store.tempModalPreset
  const presetDomain = preset?.domain_id && grants.value.some(g => g.domain_id === preset.domain_id) ? preset.domain_id : null
  domainId.value = presetDomain || grants.value[0]?.domain_id || null
  tag.value = ''
  note.value = ''
  errorMsg.value = ''
  created.value = null
  copied.value = false
  submitting.value = false
  const def = defaultTtl(store.adminCap)
  const match = presets.value.find(p => p.hours === def)
  if (match) {
    ttlChoice.value = match.hours
    customHours.value = ''
  } else {
    ttlChoice.value = 'custom'
    customHours.value = String(def)
  }
}

watch(
  () => store.isTempModalOpen,
  async (open) => {
    if (!open) return
    resetForm()
    store.refreshAuthMe()
    await nextTick()
    ;(isCustomMode.value ? tagInputRef.value : noteInputRef.value)?.focus({ preventScroll: true })
  }
)

const close = () => {
  if (submitting.value) return
  store.closeTempModal()
}

const submit = async () => {
  if (!canSubmit.value) return
  submitting.value = true
  errorMsg.value = ''
  try {
    const data = await store.createTempMailbox({
      domain_id: grant.value.domain_id,
      prefix: isCustomMode.value ? normalizeTag(tagRaw.value) : '',
      name: note.value,
      ttl_hours: effectiveTtl.value
    })
    created.value = data
    copied.value = await copyQuietly(data.address)
  } catch (err) {
    errorMsg.value = String(err?.message || '创建失败').replace(/^[A-Z_]+:\s*/, '')
  } finally {
    submitting.value = false
  }
}

const copyQuietly = async (text) => {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {}
  return false
}

const copyCreated = async () => {
  if (!created.value) return
  copied.value = await store.copyAddress(created.value.address)
}

const createAnother = async () => {
  const keepDomain = domainId.value
  resetForm()
  domainId.value = keepDomain
  await nextTick()
  ;(isCustomMode.value ? tagInputRef.value : noteInputRef.value)?.focus({ preventScroll: true })
}

const onKeydown = (e) => {
  if (!store.isTempModalOpen) return
  if (e.key === 'Escape') {
    e.preventDefault()
    close()
  } else if (e.key === 'Enter' && (e.metaKey || e.ctrlKey) && !created.value) {
    e.preventDefault()
    submit()
  }
}

onMounted(() => window.addEventListener('keydown', onKeydown))
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <Transition name="fade-scale">
    <div
      v-if="store.isTempModalOpen"
      class="fixed inset-0 pm-backdrop z-50 flex items-end sm:items-center justify-center p-0 sm:p-4"
      @click.self="close"
    >
      <div
        class="tm-sheet pm-modal rounded-t-2xl sm:rounded-2xl w-full sm:max-w-[440px] max-h-[92dvh] flex flex-col"
        role="dialog"
        aria-modal="true"
        aria-labelledby="tm-title"
      >
        <!-- Header -->
        <header class="relative flex items-end justify-between gap-3 px-5 pt-12 pb-4 mb-3 flex-shrink-0 overflow-hidden rounded-t-2xl text-[#121212]">
          <GlyphField tone="lemon" :mask="created ? '✓' : '+'" :mask-scale="0.9" :cell="10" :focus-x="0.84" :seed="21" />
          <div class="relative min-w-0">
            <h3 id="tm-title" class="dc-display text-[22px]">
              {{ created ? '临时邮箱已就绪' : '新建临时邮箱' }}
            </h3>
            <p class="text-[11.5px] text-[rgba(18,18,18,0.66)] mt-1 leading-[1.45] max-w-[30ch]">
              {{ created ? '新邮箱已在左侧选中，来信会直接出现在列表里。' : '用于注册与验证，到期自动回收，随时可以续期。' }}
            </p>
          </div>
          <button
            type="button"
            @click="close"
            class="absolute top-3 right-3 w-7 h-7 rounded-full flex items-center justify-center bg-[rgba(18,18,18,0.08)] hover:bg-[rgba(18,18,18,0.16)] transition"
            aria-label="关闭"
          >
            <X class="w-4 h-4" />
          </button>
        </header>

        <!-- Success -->
        <div v-if="created" class="tm-body px-5 pb-2 space-y-4">
          <div class="tm-hero is-done">
            <div class="flex items-center gap-1.5 text-[11px] text-[var(--accent-emerald)] font-medium">
              <Check class="w-3.5 h-3.5 stroke-[2.25]" />
              <span>{{ copied ? '已创建，地址已复制到剪贴板' : '已创建' }}</span>
            </div>
            <div class="tm-address mt-2 select-all break-all">{{ created.address }}</div>
            <div class="flex flex-wrap items-center gap-x-3 gap-y-1 mt-2 text-[11.5px] text-[var(--text-muted)]">
              <span v-if="created.name" class="truncate max-w-full">{{ created.name }}</span>
              <span class="tabular-nums">{{ formatExpiry(created.expires_at) }} 到期</span>
            </div>
          </div>
          <button
            type="button"
            @click="copyCreated"
            class="pm-btn-primary w-full h-10 rounded-xl text-[13px] font-medium flex items-center justify-center gap-2"
          >
            <Check v-if="copied" class="w-4 h-4" />
            <Copy v-else class="w-4 h-4" />
            <span>{{ copied ? '已复制，再复制一次' : '复制地址' }}</span>
          </button>
        </div>

        <!-- Form -->
        <form v-else class="tm-body px-5 pb-2 space-y-4" @submit.prevent="submit">
          <!-- Live address preview -->
          <div class="tm-hero" :class="{ 'is-custom': isCustomMode }">
            <div class="tm-address" aria-live="polite">
              <span class="text-[var(--text-primary)]">{{ preview.head }}</span><span class="tm-mask">{{ preview.mask }}</span><span class="text-[var(--text-muted)]">@{{ preview.domain }}</span>
            </div>
            <p class="flex items-start gap-1.5 mt-1.5 text-[11.5px] leading-[1.45] text-[var(--text-muted)]">
              <Shuffle v-if="!isCustomMode" class="w-3 h-3 mt-[2px] flex-shrink-0" />
              <Tag v-else class="w-3 h-3 mt-[2px] flex-shrink-0" />
              <span v-if="!isCustomMode">此域名仅允许系统随机前缀，避免地址被猜到。用途写在下面的备注里，日后搜索即可找回。</span>
              <span v-else>前缀由命名空间 <code class="font-mono text-[var(--text-secondary)]">{{ grant?.namespace }}</code>、你的标签和 4 位随机码组成；标签留空则整段随机。</span>
            </p>
          </div>

          <!-- Domain -->
          <fieldset v-if="grants.length > 1" class="space-y-1.5">
            <legend class="tm-label">域名</legend>
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="g in grants"
                :key="g.domain_id"
                type="button"
                @click="domainId = g.domain_id"
                :aria-pressed="grant?.domain_id === g.domain_id"
                :class="['tm-chip font-mono', grant?.domain_id === g.domain_id ? 'is-on' : '']"
              >
                @{{ g.domain_name }}
              </button>
            </div>
          </fieldset>

          <!-- Tag (namespaced_custom only) -->
          <label v-if="isCustomMode" class="block space-y-1.5">
            <span class="tm-label">标签 <span class="text-[var(--text-faint)] font-normal">选填</span></span>
            <span class="tm-field flex items-center overflow-hidden" :class="{ 'is-invalid': tagInvalid }">
              <span class="pl-3 pr-0.5 font-mono text-[12.5px] text-[var(--text-muted)] flex-shrink-0">{{ grant?.namespace }}-</span>
              <input
                ref="tagInputRef"
                v-model="tag"
                type="text"
                autocomplete="off"
                autocapitalize="off"
                spellcheck="false"
                maxlength="24"
                placeholder="cursor"
                class="flex-1 min-w-0 bg-transparent py-2 pr-1 font-mono text-[12.5px] text-[var(--text-primary)] placeholder-[var(--text-faint)] focus:outline-none"
              />
              <span class="pr-3 font-mono text-[12.5px] text-[var(--text-faint)] flex-shrink-0">-xxxx</span>
            </span>
            <span v-if="tagInvalid" class="block text-[11px] text-[var(--accent-rose)]">标签至少需要 2 位字母或数字</span>
          </label>

          <!-- Note -->
          <label class="block space-y-1.5">
            <span class="tm-label">用途备注</span>
            <input
              ref="noteInputRef"
              v-model="note"
              type="text"
              maxlength="100"
              placeholder="注册 Cursor，便于日后找回"
              class="tm-field w-full px-3 py-2 text-[12.5px] text-[var(--text-primary)] placeholder-[var(--text-faint)] focus:outline-none"
            />
          </label>

          <!-- TTL -->
          <div class="space-y-1.5">
            <div class="flex items-baseline justify-between gap-2">
              <span class="tm-label">有效期</span>
              <span class="text-[11px] text-[var(--text-faint)] tabular-nums">上限 {{ formatTtl(maxTtl) }}</span>
            </div>
            <div class="tm-seg" role="radiogroup" aria-label="有效期">
              <button
                v-for="p in presets"
                :key="p.hours"
                type="button"
                role="radio"
                :aria-checked="ttlChoice === p.hours"
                @click="ttlChoice = p.hours"
                :class="['tm-seg-item tabular-nums', ttlChoice === p.hours ? 'is-on' : '']"
              >
                {{ p.label }}
              </button>
              <button
                type="button"
                role="radio"
                :aria-checked="ttlChoice === 'custom'"
                @click="ttlChoice = 'custom'"
                :class="['tm-seg-item', ttlChoice === 'custom' ? 'is-on' : '']"
              >
                自定义
              </button>
            </div>
            <div v-if="ttlChoice === 'custom'" class="tm-field flex items-center overflow-hidden">
              <input
                v-model="customHours"
                type="number"
                inputmode="numeric"
                min="1"
                :max="maxTtl"
                step="1"
                placeholder="例如 72"
                class="flex-1 min-w-0 bg-transparent px-3 py-2 text-[12.5px] tabular-nums text-[var(--text-primary)] placeholder-[var(--text-faint)] focus:outline-none"
              />
              <span class="pr-3 text-[12px] text-[var(--text-muted)] flex-shrink-0">小时</span>
            </div>
            <p class="flex items-center gap-1.5 text-[11.5px] text-[var(--text-muted)] tabular-nums min-h-[17px]">
              <Timer class="w-3 h-3 flex-shrink-0" />
              <span v-if="expiryPreview">
                将于 <span class="text-[var(--text-secondary)]">{{ expiryPreview }}</span> 到期<template v-if="customClamped">（已按上限截断）</template>
              </span>
              <span v-else>请输入 1 – {{ maxTtl }} 之间的小时数</span>
            </p>
          </div>

          <p v-if="errorMsg" class="text-[12px] leading-[1.45] text-[var(--accent-rose)]" role="alert">{{ errorMsg }}</p>
          <button type="submit" class="hidden" aria-hidden="true" tabindex="-1" />
        </form>

        <!-- Footer -->
        <footer class="flex items-center justify-between gap-3 px-5 pt-3 pb-safe-card sm:pb-4 border-t border-[var(--border-hairline)] flex-shrink-0">
          <div class="text-[11.5px] text-[var(--text-muted)] tabular-nums min-w-0 truncate">
            <template v-if="quota > 0">
              已用 <span :class="quotaFull ? 'text-[var(--accent-amber)] font-medium' : 'text-[var(--text-secondary)]'">{{ used }}</span> / {{ quota }}
              <template v-if="quotaFull"> · 配额已满</template>
            </template>
          </div>
          <div v-if="created" class="flex items-center gap-2 flex-shrink-0">
            <button
              type="button"
              @click="createAnother"
              :disabled="quotaFull"
              class="px-3 py-1.5 rounded-lg text-[12px] text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-40 transition"
            >
              再建一个
            </button>
            <button type="button" @click="close" class="pm-btn-primary px-4 py-1.5 rounded-lg text-[12px] font-medium">
              完成
            </button>
          </div>
          <div v-else class="flex items-center gap-2 flex-shrink-0">
            <button
              type="button"
              @click="close"
              class="px-3 py-1.5 rounded-lg text-[12px] text-[var(--text-secondary)] hover:bg-[var(--bg-hover)] transition"
            >
              取消
            </button>
            <button
              type="button"
              @click="submit"
              :disabled="!canSubmit"
              class="pm-btn-primary px-4 py-1.5 rounded-lg text-[12px] font-medium flex items-center gap-1.5 disabled:opacity-40"
            >
              <span>{{ submitting ? '创建中…' : '创建' }}</span>
              <ArrowRight v-if="!submitting" class="w-3.5 h-3.5" />
            </button>
          </div>
        </footer>
      </div>
    </div>
  </Transition>
</template>

<style scoped>
.tm-sheet {
  overscroll-behavior: contain;
}
.tm-body {
  overflow-y: auto;
  overscroll-behavior: contain;
  min-height: 0;
}
.tm-label {
  display: block;
  font-size: 11.5px;
  font-weight: 500;
  line-height: 1.3;
  color: var(--text-secondary);
}
.tm-hero {
  padding: 14px 16px;
  border-radius: 12px;
  background: var(--bg-subtle);
  box-shadow: inset 0 0 0 1px var(--border-hairline);
}
.tm-hero.is-done {
  background: color-mix(in srgb, var(--accent-emerald) 7%, var(--bg-subtle));
}
.tm-address {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: 15px;
  line-height: 1.35;
  font-weight: 500;
  letter-spacing: -0.01em;
  color: var(--text-primary);
  overflow-wrap: anywhere;
}
.tm-mask {
  color: var(--text-faint);
  letter-spacing: 0.04em;
}
.tm-field {
  border-radius: 10px;
  background: var(--bg-input);
  box-shadow: inset 0 0 0 1px var(--border-hairline);
  transition: box-shadow 140ms ease;
}
.tm-field:focus-within,
input.tm-field:focus {
  box-shadow: inset 0 0 0 1px var(--border-focus);
}
.tm-field.is-invalid {
  box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent-rose) 60%, transparent);
}
.tm-chip {
  padding: 5px 10px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1.2;
  color: var(--text-secondary);
  background: var(--bg-subtle);
  box-shadow: inset 0 0 0 1px var(--border-hairline);
  transition: all 140ms ease;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.tm-chip:hover {
  color: var(--text-primary);
}
.tm-chip.is-on {
  color: var(--text-primary);
  background: var(--bg-active);
  box-shadow: inset 0 0 0 1px var(--border-focus);
  font-weight: 500;
}
/* Segmented control: outer radius 10 = inner 8 + 2 padding */
.tm-seg {
  display: flex;
  padding: 2px;
  border-radius: 10px;
  background: var(--bg-input);
  box-shadow: inset 0 0 0 1px var(--border-hairline);
}
.tm-seg-item {
  flex: 1 1 0;
  min-width: 0;
  height: 28px;
  border-radius: 8px;
  font-size: 12px;
  line-height: 1;
  white-space: nowrap;
  color: var(--text-muted);
  transition: all 140ms ease;
}
.tm-seg-item:hover {
  color: var(--text-primary);
}
.tm-seg-item.is-on {
  color: var(--text-primary);
  font-weight: 500;
  background: var(--bg-reader);
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.12), inset 0 0 0 1px var(--border-hairline);
}
input[type='number']::-webkit-inner-spin-button,
input[type='number']::-webkit-outer-spin-button {
  -webkit-appearance: none;
  margin: 0;
}
input[type='number'] {
  -moz-appearance: textfield;
}
@media (max-width: 640px) {
  .tm-address {
    font-size: 14px;
  }
  .tm-seg-item {
    height: 34px;
  }
}
</style>
