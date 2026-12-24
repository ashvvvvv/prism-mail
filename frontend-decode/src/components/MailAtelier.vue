<script setup>
import { ref, computed } from 'vue'
import { useMailStore } from '../stores/mail'
import PixelAvatar from './PixelAvatar.vue'
import GlyphField from './GlyphField.vue'
import DecodeText from './DecodeText.vue'
import PostStamp from './PostStamp.vue'
import SafeMailHtml from './SafeMailHtml.vue'
import { folderLook, tone } from './glyphTones'
import { ZoomIn, ZoomOut, Download, ArrowLeft, Loader2 } from 'lucide-vue-next'
import { Reply, Pencil, Star, Trash2, FileText, Copy, Check, Sun, Moon } from './pixelIcons'

const store = useMailStore()
const zoom = ref(1)
const copiedCode = ref(false)
const htmlPaperMode = ref(true) // true = crisp white paper for HTML mails, false = adaptive dark

const handleBack = () => {
  if (window.history.state?.prismReader) {
    window.history.back()
  } else {
    store.closeMail()
  }
}

const zoomIn = () => {
  if (zoom.value < 1.4) zoom.value = Math.round((zoom.value + 0.1) * 10) / 10
}

const zoomOut = () => {
  if (zoom.value > 0.8) zoom.value = Math.round((zoom.value - 0.1) * 10) / 10
}

const toggleStar = () => {
  if (store.selectedMailDetail) {
    store.updateMailStatus(store.selectedMailDetail.id, {
      is_starred: !store.selectedMailDetail.is_starred
    })
  }
}

const handleDelete = () => {
  if (store.selectedMailDetail) {
    store.deleteMail(store.selectedMailDetail.id)
  }
}

const parseSender = (raw) => {
  if (!raw) return { name: '未知发件人', email: '' }
  const match = raw.match(/^([^<]+)<([^>]+)>$/)
  if (match) {
    return {
      name: match[1].trim().replace(/^["']|["']$/g, '') || match[2].trim(),
      email: match[2].trim()
    }
  }
  return { name: raw.trim(), email: raw.trim() }
}

const look = computed(() => {
  const l = folderLook(store.selectedFolder)
  return { ...l, t: tone(l.tone) }
})
const folderName = computed(() => ({
  inbox: '收件箱', starred: '星标', sent: '已发送', drafts: '草稿', quarantine: '隔离区', trash: '废纸篓'
}[store.selectedFolder] || store.selectedFolder))

const senderInfo = computed(() => parseSender(store.selectedMailDetail?.sender))
const isDraft = computed(() => store.selectedMailDetail?.folder === 'drafts')

const extractedCode = computed(() => {
  const detail = store.selectedMailDetail
  if (!detail) return null
  const text = `${detail.subject || ''} ${detail.body_text || ''}`
  const kwMatch = text.match(/(?:验证码|代码|code|verification|passcode|otp|pin)[^0-9A-Za-z]{0,20}\b([0-9]{4,8})\b/i)
  if (kwMatch) return kwMatch[1]
  const subjMatch = (detail.subject || '').match(/\b([0-9]{6})\b/)
  if (subjMatch) return subjMatch[1]
  return null
})

const copyCode = async (code) => {
  try {
    await navigator.clipboard.writeText(code)
    copiedCode.value = true
    store.notify(`验证码 ${code} 已复制`, 'success')
    setTimeout(() => {
      copiedCode.value = false
    }, 1800)
  } catch {}
}

const copyAddress = async (addr) => {
  if (!addr) return
  try {
    await navigator.clipboard.writeText(addr)
    store.notify(`已复制 ${addr}`)
  } catch {}
}

const handleEditDraft = () => {
  const detail = store.selectedMailDetail
  if (!detail) return
  let resolvedMailboxId = detail.mailbox_id || null
  if (!resolvedMailboxId && senderInfo.value.email) {
    const senderAddr = senderInfo.value.email.toLowerCase()
    const matched = store.allMailboxes.find(
      m => String(m.address || '').toLowerCase() === senderAddr
    )
    if (matched) resolvedMailboxId = matched.id
  }
  store.openCompose({
    mailboxId: resolvedMailboxId,
    fromAddress: senderInfo.value.email || '',
    recipient: detail.recipient || '',
    subject: detail.subject || '',
    body: detail.body_text || '',
    draftMailId: detail.id
  })
}

const handleReply = () => {
  const detail = store.selectedMailDetail
  if (!detail) return
  if (detail.folder === 'drafts') {
    handleEditDraft()
    return
  }
  const replyTo = senderInfo.value.email
  const subj = detail.subject && detail.subject.toLowerCase().startsWith('re:')
    ? detail.subject
    : `Re: ${detail.subject || ''}`
  store.openCompose({
    mailboxId: detail.mailbox_id,
    recipient: replyTo,
    subject: subj,
    body: ''
  })
}

const formatFullDate = (iso) => {
  if (!iso) return ''
  return new Date(iso).toLocaleString('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false
  })
}

defineExpose({
  triggerReply: handleReply
})
</script>

<template>
  <main class="flex-1 bg-[var(--bg-reader)] flex flex-col overflow-hidden relative">
    <div v-if="store.selectedMailDetail" class="h-full flex flex-col">
      <!-- Minimalist Sticky Action Bar -->
      <header class="h-14 px-3.5 sm:px-6 flex items-center justify-between gap-2 flex-shrink-0">
        <div class="flex items-center gap-1.5">
          <button
            @click="handleBack"
            class="lg:hidden h-8 px-2.5 -ml-1 rounded-[9px] bg-[var(--bg-hover)] hover:bg-[var(--bg-active)] text-[var(--text-primary)] text-[12px] font-medium flex items-center gap-1 transition"
          >
            <ArrowLeft class="w-3.5 h-3.5" />
            <span>返回</span>
          </button>

          <button
            v-if="isDraft && store.canSend"
            type="button"
            @click="handleEditDraft"
            class="h-8 px-3 rounded-[9px] pm-btn-primary text-[12px] font-medium flex items-center gap-1.5 transition"
            title="继续编辑草稿并发送 (R)"
          >
            <Pencil class="w-3.5 h-3.5" />
            <span>编辑并发送</span>
          </button>

          <button
            v-else-if="!isDraft && store.canSend"
            @click="handleReply"
            class="h-8 px-3 rounded-[9px] bg-[var(--bg-hover)] hover:bg-[var(--bg-active)] text-[var(--text-primary)] text-[12px] font-medium flex items-center gap-1.5 transition"
          >
            <Reply class="w-3.5 h-3.5" />
            <span>回复</span>
            <kbd class="hidden sm:inline text-[10px] font-mono text-[var(--text-muted)] ml-0.5">R</kbd>
          </button>

          <button
            @click="toggleStar"
            :class="[
              'h-8 w-8 rounded-[9px] flex items-center justify-center hover:bg-[var(--bg-hover)] transition',
              store.selectedMailDetail.is_starred ? 'text-[var(--accent-amber)]' : 'text-[var(--text-muted)] hover:text-[var(--text-primary)]'
            ]"
            title="星标"
          >
            <Star class="w-3.5 h-3.5" :fill="store.selectedMailDetail.is_starred ? 'currentColor' : 'none'" />
          </button>

          <button
            @click="handleDelete"
            class="h-8 w-8 rounded-[9px] flex items-center justify-center text-[var(--text-muted)] hover:text-[var(--accent-rose)] hover:bg-[var(--bg-hover)] transition"
            title="移至废纸篓"
            aria-label="移至废纸篓"
          >
            <Trash2 class="w-3.5 h-3.5" />
          </button>
        </div>

        <div class="flex items-center gap-2 text-[var(--text-muted)]">
          <!-- HTML Paper vs Adaptive Toggle -->
          <button
            v-if="store.selectedMailDetail.body_html && store.theme === 'night'"
            @click="htmlPaperMode = !htmlPaperMode"
            class="h-8 px-2.5 rounded-[9px] bg-[var(--bg-hover)] hover:bg-[var(--bg-active)] text-[11px] flex items-center gap-1.5 transition text-[var(--text-secondary)]"
            title="切换信纸底色"
          >
            <Sun v-if="htmlPaperMode" class="w-3 h-3" />
            <Moon v-else class="w-3 h-3" />
            <span>{{ htmlPaperMode ? '白纸' : '暗底' }}</span>
          </button>

          <div class="hidden sm:flex items-center h-8 bg-[var(--bg-hover)] rounded-[9px] px-1">
            <button @click="zoomOut" class="p-1 hover:text-[var(--text-primary)] transition" title="缩小">
              <ZoomOut class="w-3 h-3" />
            </button>
            <span class="px-1.5 text-[10.5px] font-mono tabular-nums text-[var(--text-secondary)]">
              {{ Math.round(zoom * 100) }}%
            </span>
            <button @click="zoomIn" class="p-1 hover:text-[var(--text-primary)] transition" title="放大">
              <ZoomIn class="w-3 h-3" />
            </button>
          </div>
        </div>
      </header>

      <!-- Scrollable Editorial Canvas -->
      <div class="flex-1 overflow-y-auto px-4 sm:px-6 md:px-10 pt-3 md:pt-5 pb-safe-reader">
        <div class="max-w-3xl mx-auto space-y-6">
          <!-- Subject & Sender Header -->
          <div class="relative space-y-4 pb-5 border-b border-[var(--border-hairline)]">
            <PostStamp
              :key="`stamp-${store.selectedMailDetail.id}`"
              class="dc-stamp-in hidden md:block absolute right-0 -top-1"
              :seed="(senderInfo.email || senderInfo.name).toLowerCase()"
              :label="(senderInfo.email.split('@')[1] || senderInfo.name)"
              :date="store.selectedMailDetail.created_at"
            />
            <h1 class="dc-display text-[24px] md:text-[38px] md:pr-[184px] md:min-h-[96px] text-[var(--text-primary)]">
              <DecodeText :key="store.selectedMailDetail.id" :text="store.selectedMailDetail.subject || '(无主题)'" />
            </h1>

            <div class="flex items-center justify-between gap-4 flex-wrap">
              <div class="flex items-center gap-3 min-w-0">
                <PixelAvatar :seed="(senderInfo.email || senderInfo.name).toLowerCase()" :size="36" />
                <div class="min-w-0 space-y-0.5">
                  <div class="flex items-center gap-2 text-[13px] truncate">
                    <span class="font-semibold text-[var(--text-primary)]">{{ senderInfo.name }}</span>
                    <button
                      v-if="senderInfo.email && senderInfo.email !== senderInfo.name"
                      @click="copyAddress(senderInfo.email)"
                      class="text-[11.5px] font-mono text-[var(--text-muted)] hover:text-[var(--text-secondary)] truncate transition"
                      title="点击复制发件人地址"
                    >
                      {{ senderInfo.email }}
                    </button>
                  </div>
                  <div class="flex items-center gap-1.5 text-[11.5px] text-[var(--text-muted)] font-mono truncate">
                    <span>收件</span>
                    <button
                      @click="copyAddress(store.selectedMailDetail.recipient)"
                      class="text-[var(--text-secondary)] hover:text-[var(--text-primary)] transition"
                      title="点击复制收件邮箱"
                    >
                      {{ store.selectedMailDetail.recipient }}
                    </button>
                  </div>
                </div>
              </div>

              <time class="text-[11.5px] font-mono tabular-nums text-[var(--text-muted)] flex-shrink-0">
                {{ formatFullDate(store.selectedMailDetail.created_at) }}
              </time>
            </div>

            <!-- Decoded verification code: the one blue moment in the reader -->
            <div
              v-if="extractedCode"
              class="relative overflow-hidden rounded-[16px] bg-[var(--glyph-bg)] text-white"
            >
              <GlyphField
                :key="`otp-${store.selectedMailDetail.id}`"
                :seed="extractedCode.length * 7 + Number(extractedCode.slice(-2))"
                :cell="13"
                :focus-x="0.6"
                :focus-y="0.5"
                :spread="0.19"
                :trail="2"
                :compact-focus-x="0.9"
              />
              <div class="relative flex items-end justify-between gap-4 px-5 sm:px-6 py-5">
                <div class="min-w-0">
                  <span class="block text-[12px] font-medium text-white/80">验证码</span>
                  <span class="block mt-1 text-[34px] sm:text-[44px] leading-none font-mono font-semibold tracking-[0.08em] tabular-nums">
                    {{ extractedCode }}
                  </span>
                </div>
                <button
                  type="button"
                  @click="copyCode(extractedCode)"
                  class="flex-shrink-0 inline-flex items-center gap-1.5 h-9 px-4 rounded-full bg-white text-[#121212] text-[12.5px] font-medium hover:bg-white/90 focus-visible:outline-white transition"
                >
                  <Check v-if="copiedCode" class="w-3.5 h-3.5" />
                  <Copy v-else class="w-3.5 h-3.5" />
                  <span>{{ copiedCode ? '已复制' : '复制' }}</span>
                </button>
              </div>
            </div>
          </div>

          <!-- Mail Body -->
          <div
            class="transition-transform origin-top-left"
            :style="{ transform: `scale(${zoom})` }"
          >
            <SafeMailHtml
              v-if="store.selectedMailDetail.body_html"
              :html="store.selectedMailDetail.body_html"
              :class="[
                'text-[14px] leading-relaxed',
                htmlPaperMode || store.theme === 'day' ? 'pm-mail-paper' : 'pm-mail-adaptive'
              ]"
            />
            <div
              v-else
              class="text-[var(--text-primary)] text-[14px] whitespace-pre-wrap leading-[1.75] font-sans py-1"
            >{{ store.selectedMailDetail.body_text }}</div>

            <!-- Attachments -->
            <div
              v-if="store.selectedMailDetail.has_attachments && store.selectedMailDetail.attachments?.length"
              class="mt-8 pt-6 border-t border-[var(--border-hairline)]"
            >
              <h4 class="text-[11.5px] font-medium text-[var(--text-muted)] mb-3">
                附件 · {{ store.selectedMailDetail.attachments.length }}
              </h4>
              <div class="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <a
                  v-for="(att, idx) in store.selectedMailDetail.attachments"
                  :key="`${idx}-${att.name}`"
                  :href="att.download_url || `/api/mails/${store.selectedMailDetail.id}/attachments/${att.index ?? idx}`"
                  :download="att.name"
                  class="p-3 rounded-xl bg-[var(--bg-card)] hover:bg-[var(--bg-active)] flex items-center justify-between transition cursor-pointer no-underline"
                >
                  <div class="flex items-center gap-2.5 truncate">
                    <FileText class="w-4 h-4 text-[var(--text-secondary)] flex-shrink-0" />
                    <div class="truncate">
                      <p class="text-[12.5px] font-medium text-[var(--text-primary)] truncate">{{ att.name }}</p>
                      <p class="text-[10.5px] font-mono text-[var(--text-muted)]">{{ att.size }}</p>
                    </div>
                  </div>
                  <Download class="w-3.5 h-3.5 text-[var(--text-muted)]" />
                </a>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Mobile / Async Detail Loading State -->
    <div v-else-if="store.selectedMail" class="h-full flex flex-col">
      <header class="lg:hidden h-14 px-3.5 flex items-center flex-shrink-0">
        <button
          @click="handleBack"
          class="h-8 px-2.5 -ml-1 rounded-[9px] bg-[var(--bg-hover)] hover:bg-[var(--bg-active)] text-[var(--text-primary)] text-[12px] font-medium flex items-center gap-1 transition"
        >
          <ArrowLeft class="w-3.5 h-3.5" />
          <span>返回</span>
        </button>
      </header>
      <div class="flex-1 flex items-center justify-center text-[var(--text-muted)]">
        <Loader2 class="w-5 h-5 animate-spin opacity-60" />
      </div>
    </div>

    <!-- Empty State: a glyph planet in the current folder's colour -->
    <div v-else class="h-full p-2.5 select-none">
      <div class="relative h-full overflow-hidden rounded-[8px]" :style="{ color: look.t.text }">
        <GlyphField
          :key="`planet-${store.selectedFolder}`"
          shape="sphere"
          ring
          :tone="look.tone"
          :set="look.set"
          :seed="5"
          :cell="15"
          :focus-x="0.62"
          :focus-y="0.4"
          :spread="0.27"
          :compact-focus-x="0.5"
        />
        <div class="absolute left-0 right-0 bottom-0 p-6 md:p-9">
          <p class="font-mono text-[12px] tabular-nums mb-3" :style="{ color: look.t.sub }">{{ look.symbol }} {{ folderName }}</p>
          <p class="dc-display text-[28px] md:text-[44px]">
            选一封邮件，<br />开始阅读
          </p>
          <div class="mt-5 flex flex-wrap items-center gap-x-5 gap-y-2 text-[12px]" :style="{ color: look.t.sub }">
            <span class="flex items-center gap-1.5">
              <kbd class="dc-kbd-tone" :style="{ background: look.t.chip, color: look.t.text }">⌘K</kbd>
              <span>命令面板</span>
            </span>
            <span v-if="store.canSend" class="flex items-center gap-1.5">
              <kbd class="dc-kbd-tone" :style="{ background: look.t.chip, color: look.t.text }">C</kbd>
              <span>撰写</span>
            </span>
            <span v-else-if="store.canCreateTemp" class="flex items-center gap-1.5">
              <kbd class="dc-kbd-tone" :style="{ background: look.t.chip, color: look.t.text }">T</kbd>
              <span>临时邮箱</span>
            </span>
            <span class="flex items-center gap-1.5">
              <kbd class="dc-kbd-tone" :style="{ background: look.t.chip, color: look.t.text }">J</kbd>
              <kbd class="dc-kbd-tone" :style="{ background: look.t.chip, color: look.t.text }">K</kbd>
              <span>翻阅</span>
            </span>
          </div>
        </div>
      </div>
    </div>
  </main>
</template>
