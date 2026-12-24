<script setup>
import { ref, computed } from 'vue'
import { useMailStore } from '../stores/mail'
import { Paperclip, CheckCheck } from 'lucide-vue-next'
import { Search, X, RotateCw, Star, Menu, PenLine, Trash2, Timer } from './pixelIcons'
import TempContextStrip from './TempContextStrip.vue'
import PixelAvatar from './PixelAvatar.vue'
import GlyphField from './GlyphField.vue'
import DecodeText from './DecodeText.vue'
import { folderLook, tone } from './glyphTones'

const store = useMailStore()
const searchInputRef = ref(null)
const localQuery = ref('')

const folderTitle = computed(() => {
  const map = {
    inbox: '收件箱',
    starred: '星标',
    sent: '已发送',
    drafts: '草稿',
    quarantine: '隔离区',
    trash: '废纸篓'
  }
  return map[store.selectedFolder] || store.selectedFolder
})

const look = computed(() => {
  const l = folderLook(store.selectedFolder)
  return { ...l, t: tone(l.tone) }
})

const bannerCount = computed(() =>
  store.selectedFolder === 'inbox'
    ? Number(store.folderCounts?.inbox_unread || 0)
    : Number(store.streamUnreadOnly ? store.displayedMails.length : store.totalMails || 0)
)

// the number itself becomes the artwork; zero falls back to the folder symbol
const bannerMask = computed(() => {
  const n = bannerCount.value
  if (!n) return look.value.symbol
  return n > 999 ? '999+' : String(n)
})

const bannerSeed = computed(() => [...store.selectedFolder].reduce((s, c) => s + c.charCodeAt(0), 0) % 97)

const bannerLine = computed(() => {
  const total = store.totalMails || 0
  if (store.selectedFolder === 'inbox') {
    const unread = Number(store.folderCounts?.inbox_unread || 0)
    return unread ? `${unread} 封未读，共 ${total} 封` : `全部读完，共 ${total} 封`
  }
  return total ? `共 ${total} 封` : '空的'
})

const SKELETON = "/ ' { } # @ * + = < > [ ] · /"
const skeletonLine = (seed, len) => {
  const g = SKELETON.split(' ')
  let s = ''
  for (let k = 0; k < len; k++) s += g[(seed * 7 + k * 13) % g.length] + ' '
  return s
}

const formatSenderName = (raw) => {
  if (!raw) return '未知发件人'
  const match = raw.match(/^([^<]+)<([^>]+)>$/)
  if (match) {
    const name = match[1].trim().replace(/^["']|["']$/g, '')
    return name || match[2].trim()
  }
  return raw.trim()
}

const senderSeed = (raw) => {
  const m = String(raw || '').match(/<([^>]+)>/)
  return (m ? m[1] : String(raw || '')).trim().toLowerCase()
}

const extractQuickOtp = (mail) => {
  const text = `${mail.subject || ''} ${mail.preview || ''}`
  const m = text.match(/(?:验证码|代码|code|verification|passcode|otp)[^0-9A-Za-z]{0,18}\b([0-9]{4,8})\b/i)
  if (m) return m[1]
  const s = (mail.subject || '').match(/\b([0-9]{6})\b/)
  return s ? s[1] : null
}

let debounceTimer = null
const handleSearchInput = () => {
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    store.searchQuery = localQuery.value.trim()
    store.fetchMails()
  }, 180)
}

const clearSearch = () => {
  localQuery.value = ''
  store.searchQuery = ''
  store.fetchMails()
}

const clearScopeFilter = () => {
  store.selectScope({ domainId: null, mailboxId: null, labelId: null, smartFilter: null })
}

const toggleStar = (mail) => {
  store.updateMailStatus(mail.id, { is_starred: !mail.is_starred })
}

const canBulkAct = computed(() => {
  if (store.isBulkOperating) return false
  return store.streamUnreadOnly ? store.displayedMails.length > 0 : store.totalMails > 0
})

const handleBulkRead = async () => {
  if (!canBulkAct.value) return
  await store.markScopeRead()
}

const handleBulkDelete = async () => {
  if (!canBulkAct.value) return
  const isTrash = store.selectedFolder === 'trash'
  const scopePart = store.scopeLabel || '全部邮箱'
  const searchPart = store.searchQuery ? `（搜索「${store.searchQuery}」）` : ''
  const countHint = store.streamUnreadOnly ? '全部未读' : `全部 ${store.totalMails} 封`
  const ok = await store.askConfirm({
    title: isTrash ? '清空当前废纸篓' : '一键删除当前列表',
    message: isTrash
      ? `确认永久清空「${scopePart} · 废纸篓」${searchPart}中的${countHint}邮件吗？此操作无法撤销。`
      : `确认将「${scopePart} · ${folderTitle.value}」${searchPart}中的${countHint}邮件移入废纸篓吗？`,
    confirmText: isTrash ? '永久清空' : '移入废纸篓',
    danger: true
  })
  if (ok) {
    await store.deleteScopeMails({ permanent: isTrash })
  }
}

const formatTime = (iso) => {
  if (!iso) return ''
  const dt = new Date(iso)
  const now = new Date()
  if (dt.toDateString() === now.toDateString()) {
    return dt.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  }
  const yesterday = new Date(now)
  yesterday.setDate(now.getDate() - 1)
  if (dt.toDateString() === yesterday.toDateString()) {
    return '昨天'
  }
  return `${dt.getMonth() + 1}月${dt.getDate()}日`
}

defineExpose({
  focusSearch: () => searchInputRef.value?.focus()
})
</script>

<template>
  <section class="flex-shrink-0 flex flex-col select-none bg-[var(--bg-sheet)]">
    <!-- Stream Header: a coloured glyph banner per folder; the count is the artwork -->
    <div class="px-3 pt-3 pb-2.5 space-y-2.5">
      <div
        class="relative h-[124px] rounded-[18px] overflow-hidden"
        :style="{ color: look.t.text }"
      >
        <GlyphField
          :key="`banner-${store.selectedFolder}`"
          :tone="look.tone"
          :set="look.set"
          :mask="bannerMask"
          :mask-scale="0.84"
          :cell="10"
          :focus-x="0.76"
          :focus-y="0.52"
          :seed="bannerSeed"
        />
        <div class="absolute inset-x-0 top-0 p-2.5 flex items-start justify-between gap-2">
          <button
            @click="store.isMobileNavOpen = true"
            class="lg:hidden w-8 h-8 rounded-full flex items-center justify-center transition"
            :style="{ background: look.t.chip }"
            title="打开导航"
            aria-label="打开导航"
          >
            <Menu class="w-4 h-4" />
          </button>
          <button
            v-if="store.scopeLabel"
            @click="clearScopeFilter"
            class="inline-flex items-center gap-1 h-7 px-2.5 rounded-full text-[11px] font-mono min-w-0 max-w-[170px] backdrop-blur-sm transition hover:opacity-80"
            :style="{ background: look.t.chip }"
            title="清除筛选"
          >
            <span class="truncate">{{ store.scopeLabel }}</span>
            <X class="w-3 h-3 opacity-70 flex-shrink-0" />
          </button>
        </div>
        <div class="absolute left-4 bottom-3.5 right-4 pointer-events-none">
          <h2 class="dc-display text-[32px] leading-none">
            <DecodeText :text="folderTitle" />
          </h2>
          <p class="mt-1.5 text-[11.5px] font-mono tabular-nums" :style="{ color: look.t.sub }">
            {{ bannerLine }}
          </p>
        </div>
      </div>

      <div class="flex items-center gap-1.5">
        <!-- Search Input -->
        <div class="relative flex-1 min-w-0">
          <Search class="w-3.5 h-3.5 text-[var(--text-muted)] absolute left-2.5 top-[11px] sm:top-[9px]" />
          <input
            ref="searchInputRef"
            v-model="localQuery"
            @input="handleSearchInput"
            type="text"
            placeholder="搜索邮件"
            class="w-full h-9 sm:h-8 py-1.5 pl-8 pr-7 rounded-[10px] bg-[var(--bg-hover)] border border-transparent focus:border-[var(--border-focus)] focus:bg-[var(--bg-sheet)] text-[12.5px] text-[var(--text-primary)] placeholder-[var(--text-muted)] focus:outline-none transition"
          />
          <button
            v-if="localQuery"
            @click="clearSearch"
            class="absolute right-2 top-[11px] sm:top-[9px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
            aria-label="清除搜索"
          >
            <X class="w-3.5 h-3.5" />
          </button>
        </div>

        <!-- All / Unread Quick Filter -->
        <div class="inline-flex p-0.5 rounded-[9px] bg-[var(--bg-hover)] text-[11.5px] flex-shrink-0">
          <button
            @click="store.streamUnreadOnly = false"
            :class="[
              'px-2.5 py-[3px] rounded-[7px] transition',
              !store.streamUnreadOnly
                ? 'bg-[var(--bg-sheet)] text-[var(--text-primary)] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.08)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-secondary)]'
            ]"
          >
            全部
          </button>
          <button
            @click="store.streamUnreadOnly = true"
            :class="[
              'px-2.5 py-[3px] rounded-[7px] transition',
              store.streamUnreadOnly
                ? 'bg-[var(--bg-sheet)] text-[var(--text-primary)] font-medium shadow-[0_1px_2px_rgba(0,0,0,0.08)]'
                : 'text-[var(--text-muted)] hover:text-[var(--text-secondary)]'
            ]"
          >
            未读
          </button>
        </div>

        <button
          @click="store.fetchMails(true)"
          class="p-1.5 rounded-lg text-[var(--text-muted)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition flex-shrink-0"
          title="同步收件箱"
          aria-label="同步收件箱"
        >
          <RotateCw :class="['w-3.5 h-3.5', { 'animate-spin text-[var(--accent)]': store.isLoadingMails }]" />
        </button>

        <button
          v-if="store.canCreateTemp"
          type="button"
          @click="store.openTempModal()"
          class="lg:hidden p-1.5 rounded-lg text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] transition flex-shrink-0"
          title="新建临时邮箱"
          aria-label="新建临时邮箱"
        >
          <Timer class="w-3.5 h-3.5" />
        </button>

        <button
          v-if="store.canSend"
          @click="store.openCompose()"
          class="lg:hidden w-8 h-8 rounded-full pm-btn-primary flex items-center justify-center flex-shrink-0"
          title="撰写邮件"
          aria-label="撰写邮件"
        >
          <PenLine class="w-3.5 h-3.5" />
        </button>
      </div>

      <!-- Bulk Quick Actions Strip -->
      <div
        v-if="(store.streamUnreadOnly ? store.displayedMails.length : store.totalMails) > 0"
        class="flex items-center justify-between gap-2 text-[11px]"
      >
        <span class="text-[var(--text-muted)] font-mono tabular-nums truncate">
          {{ store.streamUnreadOnly ? `未读 ${store.displayedMails.length} 封` : `共 ${store.totalMails} 封` }}
        </span>
        <div class="flex items-center gap-1 flex-shrink-0">
          <button
            type="button"
            @click="handleBulkRead"
            :disabled="!canBulkAct"
            class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[var(--text-secondary)] hover:text-[var(--text-primary)] hover:bg-[var(--bg-hover)] disabled:opacity-35 disabled:cursor-not-allowed transition"
            title="将当前范围全部未读邮件标为已读"
          >
            <CheckCheck class="w-3.5 h-3.5" />
            <span>一键已读</span>
          </button>
          <button
            type="button"
            @click="handleBulkDelete"
            :disabled="!canBulkAct"
            class="inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[var(--text-secondary)] hover:text-[var(--accent-rose)] hover:bg-[var(--bg-hover)] disabled:opacity-35 disabled:cursor-not-allowed transition"
            :title="store.selectedFolder === 'trash' ? '永久清空当前废纸篓' : '将当前范围邮件一键移入废纸篓'"
          >
            <Trash2 class="w-3.5 h-3.5" />
            <span>{{ store.selectedFolder === 'trash' ? '清空废纸篓' : '一键删除' }}</span>
          </button>
        </div>
      </div>
    </div>

    <TempContextStrip />

    <!-- Stream Rows -->
    <div class="flex-1 overflow-y-auto pb-safe px-2 pt-1">
      <!-- Skeleton: rows of faint glyphs waiting to decode -->
      <div v-if="store.isLoadingMails && store.mails.length === 0" class="p-2 space-y-5" aria-label="正在加载">
        <div v-for="n in 6" :key="n" class="flex items-start gap-3 dc-glyph-skeleton" :style="{ animationDelay: `${n * 90}ms` }">
          <div class="w-8 h-8 rounded-[30%] bg-[var(--bg-hover)] flex-shrink-0 flex items-center justify-center font-mono text-[11px] text-[var(--text-faint)]">{{ '#@*+'[n % 4] }}</div>
          <div class="flex-1 min-w-0 font-mono text-[11px] leading-[1.6] text-[var(--text-faint)] overflow-hidden whitespace-nowrap">
            <p>{{ skeletonLine(n, 14) }}</p>
            <p>{{ skeletonLine(n + 3, 30) }}</p>
            <p class="opacity-60">{{ skeletonLine(n + 7, 22) }}</p>
          </div>
        </div>
      </div>

      <!-- Empty -->
      <div
        v-else-if="store.displayedMails.length === 0"
        class="h-full flex flex-col items-center justify-center p-8 text-center"
      >
        <div class="relative w-[132px] h-[132px] rounded-[28px] overflow-hidden">
          <GlyphField
            :tone="look.tone"
            :set="look.set"
            :mask="look.symbol"
            :mask-scale="0.62"
            :cell="9"
            :focus-x="0.5"
            :seed="bannerSeed + 4"
          />
        </div>
        <p class="mt-5 text-[15px] font-semibold tracking-[-0.01em] text-[var(--text-primary)]">
          {{ store.streamUnreadOnly ? '未读都看完了' : '这里还没有邮件' }}
        </p>
        <p class="mt-1 text-[12px] text-[var(--text-muted)]">
          {{ store.streamUnreadOnly ? '切回「全部」可以看已读的信。' : '新邮件到达后会自动出现在这里。' }}
        </p>
      </div>

      <!-- Items -->
      <div v-else class="space-y-px">
        <article
          v-for="mail in store.displayedMails"
          :key="mail.id"
          @click="store.selectMail(mail)"
          :class="[
            'dc-row px-3 py-2.5 cursor-pointer relative group flex items-start gap-3',
            store.selectedMail?.id === mail.id ? 'is-selected' : ''
          ]"
        >
          <PixelAvatar :seed="senderSeed(mail.sender)" :size="32" :dim="mail.is_read" class="mt-0.5" />

          <!-- Mail Content Column -->
          <div class="flex-1 min-w-0">
            <div class="flex items-center justify-between gap-2">
              <span class="flex items-center gap-1.5 min-w-0">
                <span v-if="!mail.is_read" class="dc-dot-unread" aria-label="未读" />
                <span
                  :class="[
                    'text-[13px] truncate',
                    !mail.is_read
                      ? 'font-semibold text-[var(--text-primary)]'
                      : 'font-medium text-[var(--text-secondary)]'
                  ]"
                  :title="mail.sender"
                >
                  {{ formatSenderName(mail.sender) }}
                </span>
              </span>
              <span class="text-[11px] font-mono tabular-nums text-[var(--text-muted)] flex-shrink-0">
                {{ formatTime(mail.created_at) }}
              </span>
            </div>

            <div class="flex items-center gap-1.5 mt-0.5">
              <p
                :class="[
                  'text-[12.5px] truncate',
                  !mail.is_read
                    ? 'font-medium text-[var(--text-primary)]'
                    : 'font-normal text-[var(--text-secondary)]'
                ]"
              >
                {{ mail.subject || '(无主题)' }}
              </p>
              <span
                v-if="extractQuickOtp(mail)"
                class="dc-code px-1.5 py-px rounded-full text-[10.5px] font-mono font-medium tabular-nums flex-shrink-0"
              >
                {{ extractQuickOtp(mail) }}
              </span>
            </div>

            <p class="text-[12px] text-[var(--text-muted)] truncate mt-0.5 leading-[1.5]">
              {{ mail.preview }}
            </p>

            <!-- Meta Footer (Only when unified view or starred/attachments) -->
            <div
              v-if="(!store.selectedMailboxId && mail.mailbox_address) || mail.has_attachments || mail.is_starred || (mail.tags && mail.tags.length)"
              class="flex items-center justify-between mt-1.5"
            >
              <div class="flex items-center gap-1.5 min-w-0">
                <span
                  v-if="!store.selectedMailboxId && mail.mailbox_address"
                  class="text-[10.5px] font-mono text-[var(--text-muted)] truncate"
                >
                  {{ mail.mailbox_address }}
                </span>
                <span
                  v-for="tag in mail.tags"
                  :key="tag"
                  class="px-1.5 py-px rounded-full bg-[var(--bg-pill)] text-[var(--text-secondary)] text-[10px] flex-shrink-0"
                >
                  {{ tag }}
                </span>
              </div>

              <div class="flex items-center gap-1.5 text-[var(--text-muted)] flex-shrink-0">
                <Paperclip v-if="mail.has_attachments" class="w-3 h-3" />
                <button
                  @click.stop="toggleStar(mail)"
                  :class="[
                    'transition',
                    mail.is_starred
                      ? 'text-[var(--accent-amber)]'
                      : 'opacity-0 group-hover:opacity-100 pm-touch-show hover:text-[var(--accent-amber)]'
                  ]"
                  :aria-label="mail.is_starred ? '取消星标' : '加星标'"
                >
                  <Star class="w-3.5 h-3.5" :fill="mail.is_starred ? 'currentColor' : 'none'" />
                </button>
              </div>
            </div>
          </div>
        </article>
      </div>
    </div>
  </section>
</template>
