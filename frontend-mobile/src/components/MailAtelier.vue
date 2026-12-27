<script setup>
import { ref, computed } from 'vue'
import { useMailStore } from '../stores/mail'
import PrismWordmark from './PrismWordmark.vue'
import SafeMailHtml from './SafeMailHtml.vue'
import { copyText, downloadAndShareAttachment } from '../services/mobileClient'
import {
  Reply, Pencil, ZoomIn, ZoomOut, Star, Trash2, FileText,
  Download, Copy, Check, KeyRound, Sun, Moon, ArrowLeft, Loader2
} from 'lucide-vue-next'

const store = useMailStore()
const zoom = ref(1)
const copiedCode = ref(false)
const downloadingAttachment = ref(null)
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
    await copyText(code)
    copiedCode.value = true
    store.notify(`验证码 ${code} 已复制`, 'success')
    setTimeout(() => {
      copiedCode.value = false
    }, 1800)
  } catch {
    store.notify('复制失败，请重试', 'error')
  }
}

const copyAddress = async (addr) => {
  if (!addr) return
  try {
    await copyText(addr)
    store.notify(`已复制 ${addr}`)
  } catch {
    store.notify('复制失败，请重试', 'error')
  }
}

const handleAttachment = async (att, idx) => {
  if (downloadingAttachment.value !== null) return
  const key = `${idx}-${att.name}`
  downloadingAttachment.value = key
  try {
    const index = att.index ?? idx
    await downloadAndShareAttachment({
      path: att.download_url || `/api/mails/${store.selectedMailDetail.id}/attachments/${index}`,
      filename: att.name || `attachment-${index}`,
      mimeType: att.content_type || att.mime_type || 'application/octet-stream'
    })
    store.notify('附件已就绪', 'success')
  } catch (error) {
    store.notify(error?.message || '附件下载失败', 'error')
  } finally {
    downloadingAttachment.value = null
  }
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
      <header class="reader-bar">
        <button class="lg:hidden" @click="handleBack" aria-label="返回邮件列表">
          <ArrowLeft :size="22" />
        </button>
        <span class="grow">{{ isDraft ? '草稿' : '邮件详情' }}</span>
        <button
          v-if="store.selectedMailDetail.body_html && store.isDarkTheme"
          @click="htmlPaperMode = !htmlPaperMode"
          :aria-label="htmlPaperMode ? '切换为深色信纸' : '切换为白色信纸'"
        >
          <Moon v-if="htmlPaperMode" :size="19" /><Sun v-else :size="19" />
        </button>
        <button
          @click="toggleStar" :aria-pressed="store.selectedMailDetail.is_starred"
          :aria-label="store.selectedMailDetail.is_starred ? '取消星标' : '添加星标'"
        >
          <Star :size="20" :fill="store.selectedMailDetail.is_starred ? 'currentColor' : 'none'" />
        </button>
        <button
          v-if="store.selectedMailDetail.folder !== 'trash'"
          @click="handleDelete" aria-label="移至废纸篓"
        >
          <Trash2 :size="19" />
        </button>
      </header>

      <!-- Scrollable Editorial Canvas -->
      <div class="reader-page flex-1 overflow-y-auto px-5 sm:px-6 md:px-10 py-6">
        <div class="max-w-3xl mx-auto space-y-6">
          <!-- Subject & Sender Editorial Header -->
          <div class="space-y-4 pb-5 border-b border-[var(--border-hairline)]">
            <h1 class="text-[23px] md:text-[25px] font-semibold tracking-[-0.02em] text-[var(--text-primary)] leading-snug">
              {{ store.selectedMailDetail.subject || '(无主题)' }}
            </h1>

            <div class="flex items-center justify-between gap-3 flex-wrap">
              <div class="flex items-center gap-3 min-w-0 max-w-full">
                <div class="w-9 h-9 rounded-full bg-[var(--bg-subtle)] border border-[var(--border-strong)] flex items-center justify-center text-[13px] font-semibold text-[var(--text-primary)] flex-shrink-0">
                  {{ senderInfo.name.charAt(0).toUpperCase() }}
                </div>
                <div class="min-w-0 space-y-0.5">
                  <div class="flex flex-wrap gap-x-2 text-[15px] break-all">
                    <span class="font-semibold text-[var(--text-primary)]">{{ senderInfo.name }}</span>
                    <button
                      v-if="senderInfo.email && senderInfo.email !== senderInfo.name"
                      @click="copyAddress(senderInfo.email)"
                      class="address"
                      title="点击复制发件人地址"
                    >
                      {{ senderInfo.email }}
                    </button>
                  </div>
                  <div class="flex items-baseline gap-1.5 text-[13px] text-[var(--text-secondary)]">
                    <span class="shrink-0">收件</span>
                    <button
                      @click="copyAddress(store.selectedMailDetail.recipient)"
                      class="address"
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

            <!-- Hero Verification Code Capsule -->
            <button
              v-if="extractedCode"
              @click="copyCode(extractedCode)"
              class="w-full py-2.5 px-4 rounded-xl bg-emerald-500/[0.08] hover:bg-emerald-500/[0.13] border border-emerald-500/25 flex items-center justify-between transition group"
            >
              <div class="flex items-center gap-3">
                <div class="w-7 h-7 rounded-lg bg-emerald-500/15 flex items-center justify-center text-[var(--accent-emerald)]">
                  <KeyRound class="w-3.5 h-3.5" />
                </div>
                <div class="text-left">
                  <span class="text-[11px] text-[var(--text-secondary)] block">动态验证码</span>
                  <span class="text-[16px] font-mono font-semibold tracking-[0.16em] text-[var(--accent-emerald)] tabular-nums">
                    {{ extractedCode }}
                  </span>
                </div>
              </div>
              <span class="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-500/15 text-[var(--accent-emerald)] text-[11.5px] font-medium">
                <Check v-if="copiedCode" class="w-3.5 h-3.5" />
                <Copy v-else class="w-3.5 h-3.5" />
                <span>{{ copiedCode ? '已复制' : '复制验证码' }}</span>
              </span>
            </button>
          </div>

          <!-- Mail Body -->
          <div
            :style="{ zoom }"
          >
            <SafeMailHtml
              v-if="store.selectedMailDetail.body_html"
              :html="store.selectedMailDetail.body_html"
              :class="[
                'text-[14px] leading-relaxed',
                htmlPaperMode || !store.isDarkTheme ? 'pm-mail-paper' : 'pm-mail-adaptive'
              ]"
            />
            <div
              v-else
              class="text-[var(--text-primary)] text-[16px] whitespace-pre-wrap leading-[1.75] font-sans py-1"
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
                <button
                  v-for="(att, idx) in store.selectedMailDetail.attachments"
                  :key="`${idx}-${att.name}`"
                  type="button"
                  :disabled="downloadingAttachment !== null"
                  @click="handleAttachment(att, idx)"
                  class="p-3 min-h-[56px] rounded-xl bg-[var(--bg-subtle)] hover:bg-[var(--bg-hover)] border border-[var(--border-hairline)] flex items-center justify-between text-left transition cursor-pointer no-underline disabled:opacity-60"
                >
                  <div class="flex items-center gap-2.5 truncate">
                    <FileText class="w-4 h-4 text-[var(--text-secondary)] flex-shrink-0" />
                    <div class="truncate">
                      <p class="text-[12.5px] font-medium text-[var(--text-primary)] truncate">{{ att.name }}</p>
                      <p class="text-[10.5px] font-mono text-[var(--text-muted)]">{{ att.size }}</p>
                    </div>
                  </div>
                  <Loader2 v-if="downloadingAttachment === `${idx}-${att.name}`" class="w-4 h-4 animate-spin text-[var(--text-secondary)]" />
                  <Download v-else class="w-3.5 h-3.5 text-[var(--text-muted)]" />
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
      <footer class="reader-bar">
        <button @click="zoomOut" aria-label="缩小" :disabled="zoom <= 0.8"><ZoomOut :size="19" /></button>
        <button @click="zoom = 1" aria-label="还原缩放">{{ Math.round(zoom * 100) }}%</button>
        <button @click="zoomIn" aria-label="放大" :disabled="zoom >= 1.4"><ZoomIn :size="19" /></button>
        <button v-if="store.canSend" class="pm-btn-primary reply" @click="handleReply">
          <Pencil v-if="isDraft" :size="18" /><Reply v-else :size="18" />
          {{ isDraft ? '继续编辑' : '回复' }}
        </button>
      </footer>
    </div>

    <!-- Mobile / Async Detail Loading State -->
    <div v-else-if="store.selectedMail" class="h-full flex flex-col">
      <header class="lg:hidden h-12 px-3.5 border-b border-[var(--border-hairline)] flex items-center flex-shrink-0">
        <button
          @click="handleBack"
          class="h-7 px-2.5 -ml-1 rounded-lg bg-[var(--bg-subtle)] hover:bg-[var(--bg-active)] border border-[var(--border-hairline)] text-[var(--text-primary)] text-[12px] font-medium flex items-center gap-1 transition"
        >
          <ArrowLeft class="w-3.5 h-3.5" />
          <span>返回</span>
        </button>
      </header>
      <div class="flex-1 flex items-center justify-center text-[var(--text-muted)]">
        <Loader2 v-if="store.isLoadingDetail" class="w-5 h-5 animate-spin opacity-60" aria-label="正在加载邮件" />
        <button v-else class="p-4" @click="store.selectMail(store.selectedMail)">邮件加载失败，点击重试</button>
      </div>
    </div>

    <!-- Architectural Empty State -->
    <div v-else class="h-full flex flex-col items-center justify-center p-8 select-none">
      <div class="flex flex-col items-center space-y-5 max-w-xs text-center">
        <PrismWordmark class="h-[18px] w-auto text-[var(--text-muted)] opacity-40" />

        <div class="flex items-center gap-4 text-[11.5px] text-[var(--text-muted)]">
          <span class="flex items-center gap-1.5">
            <kbd class="pm-kbd">⌘K</kbd>
            <span>命令面板</span>
          </span>
            <span v-if="store.canSend" class="flex items-center gap-1.5">
            <kbd class="pm-kbd">C</kbd>
            <span>撰写</span>
          </span>
          <span v-else-if="store.canCreateTemp" class="flex items-center gap-1.5">
            <kbd class="pm-kbd">T</kbd>
            <span>临时邮箱</span>
          </span>
          <span class="flex items-center gap-1.5">
            <kbd class="pm-kbd">J</kbd>
            <kbd class="pm-kbd">K</kbd>
            <span>翻阅</span>
          </span>
        </div>
      </div>
    </div>
  </main>
</template>

<style scoped>
.reader-bar {
  display: flex; align-items: center; flex: none;
  padding: 6px 12px; background: var(--bg-sheet); border-bottom: 1px solid var(--border-hairline);
  font-weight: 550; font-size: 15px;
}
.reader-bar button {
  min-width: 44px; min-height: 46px; font-size: 13px;
  color: var(--text-secondary); border-radius: 12px;
}
.reader-bar svg { margin: auto; }
.reader-bar button:hover { background: var(--bg-hover); }
.reader-bar button:disabled { opacity: .4; }
.reader-bar button[aria-pressed="true"] { color: var(--accent-amber); }
.reader-page h1 { text-wrap: balance; }
.reader-page { overflow-wrap: anywhere; overscroll-behavior: contain; }
.address { color: var(--text-secondary); font-size: 13px; overflow-wrap: anywhere; text-align: left; min-width: 0; }
footer.reader-bar {
  padding: 8px 18px calc(8px + env(safe-area-inset-bottom, 0px));
  border-top: 1px solid var(--border-hairline); border-bottom: none;
}
.reader-bar .reply {
  display: flex; align-items: center; justify-content: center; gap: 8px; padding: 0 18px; margin-left: auto;
  background: var(--btn-primary-bg); color: var(--btn-primary-text); font-size: 15px;
}
.reader-bar .reply:hover { background: var(--btn-primary-hover); }
html[data-edition="editorial"] .reply { border-radius: 4px; }
</style>
