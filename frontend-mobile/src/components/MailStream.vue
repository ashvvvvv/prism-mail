<script setup>
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { useMailStore } from '../stores/mail'
import {
  Search, X, RotateCw, Inbox, Paperclip, Star, Menu, PenLine, CheckCheck,
  Trash2, MoreHorizontal, Send, FileText, ListFilter, Copy, WifiOff
} from 'lucide-vue-next'
import { copyText } from '../services/mobileClient'
import TempContextStrip from './TempContextStrip.vue'

const store = useMailStore()
const searchInputRef = ref(null)
const localQuery = ref(store.searchQuery)
const scrollArea = ref(null)
const folders = [
  { id: 'inbox', label: '收件箱', icon: Inbox },
  { id: 'starred', label: '星标', icon: Star },
  { id: 'sent', label: '已发送', icon: Send },
  { id: 'drafts', label: '草稿', icon: FileText }
]
const hasMore = computed(() => store.mails.length < store.totalMails)
const emptyTitle = computed(() => {
  if (store.searchQuery) return '没有匹配的邮件'
  if (store.streamUnreadOnly) return hasMore.value ? '已加载的邮件都已读' : '没有未读邮件'
  return '暂无邮件'
})
watch(() => [store.mailListKey, store.streamUnreadOnly], () => {
  if (scrollArea.value) scrollArea.value.scrollTop = 0
})

const folderTitle = computed(() => {
  const map = {
    quarantine: '隔离区',
    trash: '废纸篓'
  }
  return folders.find(item => item.id === store.selectedFolder)?.label || map[store.selectedFolder] || store.selectedFolder
})

const formatSenderName = (raw) => {
  if (!raw) return '未知发件人'
  const match = raw.match(/^([^<]+)<([^>]+)>$/)
  if (match) {
    const name = match[1].trim().replace(/^["']|["']$/g, '')
    return name || match[2].trim()
  }
  return raw.trim()
}

const getInitial = (raw) => {
  const name = formatSenderName(raw)
  return (Array.from(name)[0] || '?').toUpperCase()
}

const extractQuickOtp = (mail) => {
  const text = `${mail.subject || ''} ${mail.preview || ''}`
  const m = text.match(/(?:验证码|代码|code|verification|passcode|otp)[^0-9A-Za-z]{0,18}\b([0-9]{4,8})\b/i)
  if (m) return m[1]
  const s = (mail.subject || '').match(/\b([0-9]{6})\b/)
  return s ? s[1] : null
}

const copyOtp = async (mail) => {
  try {
    await copyText(extractQuickOtp(mail))
    store.notify('验证码已复制', 'success')
  } catch {
    store.notify('复制失败，请打开邮件手动复制', 'error')
  }
}

const senderColor = (name) => {
  let n = 0
  for (const c of formatSenderName(name)) n = (n * 31 + c.codePointAt(0)) >>> 0
  return 'tone-' + (n % 5)
}

let debounceTimer = null
onBeforeUnmount(() => clearTimeout(debounceTimer))
const handleSearchInput = () => {
  clearTimeout(debounceTimer)
  debounceTimer = setTimeout(() => {
    store.searchQuery = localQuery.value.trim()
    store.fetchMails()
  }, 180)
}

const clearSearch = () => {
  clearTimeout(debounceTimer)
  localQuery.value = ''
  store.searchQuery = ''
  store.fetchMails()
}

const clearScopeFilter = () => {
  store.selectScope()
}

const toggleStar = (mail) => {
  store.updateMailStatus(mail.id, { is_starred: !mail.is_starred })
}

const canBulkAct = computed(() => {
  if (store.isBulkOperating || store.isLoadingMails || store.mailListError || localQuery.value.trim() !== store.searchQuery) return false
  return store.streamUnreadOnly ? store.displayedMails.length > 0 : store.totalMails > 0
})

const handleBulkRead = async () => {
  if (!canBulkAct.value) return
  store.isMailActionsOpen = false
  await store.markScopeRead()
}

const handleBulkDelete = async () => {
  if (!canBulkAct.value) return
  store.isMailActionsOpen = false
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
  if (Number.isNaN(dt.getTime())) return ''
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
  <section class="stream" :aria-label="folderTitle">
    <header class="stream-head">
      <div class="title-row">
        <button class="icon-btn lg:hidden" aria-label="打开邮箱导航" @click="store.isMobileNavOpen = true">
          <Menu :size="22" />
        </button>
        <h1 class="truncate">{{ folderTitle }}</h1>
        <span class="total">{{ store.streamUnreadOnly ? store.displayedMails.length : store.totalMails }} 封</span>
        <span class="grow" />
        <button class="icon-btn" aria-label="刷新邮件" :disabled="store.isLoadingMails" @click="store.fetchMails(true)">
          <RotateCw :size="19" :class="{ 'animate-spin': store.isLoadingMails }" />
        </button>
        <button class="icon-btn lg:hidden" aria-label="账户与设置" @click="store.isSettingsOpen = true">
          <span class="profile">{{ getInitial(store.identityLabel || 'P') }}</span>
        </button>
        <button v-if="store.canSend" class="icon-btn hidden lg:flex" aria-label="写信" @click="store.openCompose()">
          <PenLine :size="19" />
        </button>
      </div>

      <div v-if="store.scopeLabel" class="scope">
        <button title="清除邮箱筛选" @click="clearScopeFilter">
          <span class="truncate">{{ store.scopeLabel }}</span><X :size="15" />
        </button>
      </div>
      <div class="tools">
        <div class="search">
          <Search :size="18" />
          <input
            ref="searchInputRef" v-model="localQuery" type="search" aria-label="搜索邮件"
            placeholder="搜索邮件" enterkeyhint="search" autocomplete="off"
            @input="handleSearchInput" @keydown.enter.prevent="searchInputRef.blur()"
          >
          <button v-if="localQuery" aria-label="清除搜索" type="button" class="icon-btn" @click.prevent="clearSearch">
            <X :size="16" />
          </button>
        </div>
        <button
          class="unread-filter" :aria-pressed="store.streamUnreadOnly"
          @click="store.streamUnreadOnly = !store.streamUnreadOnly"
        >
          <ListFilter :size="17" />未读
        </button>
        <button
          class="icon-btn" aria-label="批量操作" aria-controls="bulk-actions"
          :aria-expanded="store.isMailActionsOpen" @click="store.isMailActionsOpen = !store.isMailActionsOpen"
        >
          <MoreHorizontal :size="21" />
        </button>
      </div>
      <div v-if="store.isMailActionsOpen" id="bulk-actions" class="bulk">
        <button :disabled="!canBulkAct" @click="handleBulkRead"><CheckCheck :size="17" />全部标为已读</button>
        <button :disabled="!canBulkAct" @click="handleBulkDelete">
          <Trash2 :size="16" />{{ store.selectedFolder === 'trash' ? '清空废纸篓' : '批量删除' }}
        </button>
      </div>
    </header>
    <TempContextStrip />

    <div ref="scrollArea" class="messages" :aria-busy="store.isLoadingMails">
      <div v-if="store.isLoadingMails && !store.mails.length" class="p-4 space-y-6" role="status" aria-label="正在加载邮件">
        <div v-for="n in 5" :key="n" class="animate-pulse flex gap-3">
          <div class="w-10 h-10 rounded-full bg-[var(--bg-hover)]" />
          <div class="flex-1 space-y-3 pt-1">
            <div class="h-3 bg-[var(--bg-hover)] rounded w-1/3" />
            <div class="h-3 bg-[var(--bg-hover)] rounded w-4/5" />
            <div class="h-2 bg-[var(--bg-subtle)] rounded w-3/5" />
          </div>
        </div>
      </div>
      <div v-else-if="!store.displayedMails.length && !store.mailListError" class="empty" role="status">
        <Search v-if="store.searchQuery" :size="32" />
        <Inbox v-else :size="36" />
        <p>{{ emptyTitle }}</p>
        <button v-if="store.searchQuery" @click="clearSearch">清除搜索</button>
        <button v-else-if="store.streamUnreadOnly" @click="store.streamUnreadOnly = false">显示全部邮件</button>
      </div>
      <article
        v-for="mail in store.displayedMails" :key="mail.id"
        :class="['message', { unread: !mail.is_read, selected: store.selectedMail?.id === mail.id }]"
      >
        <button class="open-mail" @click="store.isMailActionsOpen = false; store.selectMail(mail)">
          <span :class="['monogram', senderColor(mail.sender)]" aria-hidden="true">{{ getInitial(mail.sender) }}</span>
          <span class="mail-lines">
            <span class="line">
              <span v-if="!mail.is_read" class="sr-only">未读</span>
              <span class="sender truncate">{{ formatSenderName(mail.sender) }}</span>
              <Paperclip v-if="mail.has_attachments" class="clip" :size="14" aria-label="有附件" />
              <time>{{ formatTime(mail.created_at) }}</time>
            </span>
            <span class="subject truncate">{{ mail.subject || '(无主题)' }}</span>
            <span v-if="mail.preview" class="preview truncate">{{ mail.preview }}</span>
            <span v-if="(!store.selectedMailboxId && mail.mailbox_address) || mail.tags?.length" class="meta">
              <span v-if="!store.selectedMailboxId && mail.mailbox_address" class="truncate">{{ mail.mailbox_address }}</span>
              <span v-for="tag in mail.tags" :key="tag" class="tag truncate">{{ tag }}</span>
            </span>
          </span>
        </button>
        <button
          class="star icon-btn" :aria-label="mail.is_starred ? '取消星标' : '添加星标'"
          :aria-pressed="mail.is_starred" @click="toggleStar(mail)"
        >
          <Star :size="18" :fill="mail.is_starred ? 'currentColor' : 'none'" />
        </button>
        <button v-if="extractQuickOtp(mail)" class="otp" @click="copyOtp(mail)">
          <Copy :size="15" /><span class="sr-only">复制验证码</span>{{ extractQuickOtp(mail) }}
        </button>
      </article>
      <div v-if="store.mailListError" class="retry" role="alert">
        <WifiOff :size="17" />邮件加载失败
        <button @click="store.fetchMails(store.mailListError.forceSync, store.mailListError.append)">重试</button>
      </div>
      <button v-else-if="hasMore" class="load-more" :disabled="store.isLoadingMails" @click="store.fetchMails(false, true)">
        {{ store.isLoadingMails ? '正在加载…' : '加载更多邮件' }}
      </button>
    </div>

    <nav class="dock lg:hidden" aria-label="常用文件夹">
      <button
        v-for="item in folders" :key="item.id"
        :aria-current="store.selectedFolder === item.id ? 'page' : undefined"
        @click="store.selectFolder(item.id)"
      >
        <span class="nav-icon">
          <component :is="item.icon" :size="20" />
          <span v-if="item.id === 'inbox' && store.folderCounts.inbox_unread" class="badge">
            {{ store.folderCounts.inbox_unread > 99 ? '99+' : store.folderCounts.inbox_unread }}
          </span>
        </span>
        {{ item.label }}
      </button>
      <button v-if="store.canSend" class="write" @click="store.openCompose()"><PenLine :size="19" />写信</button>
    </nav>
  </section>
</template>

<style scoped>
.stream {
  --pad: 18px;
  --corner: 12px;
  --tint: var(--accent-ink, var(--accent-blue));
  display: flex; flex-direction: column; min-width: 0; flex-shrink: 0;
  background: var(--bg-sheet); user-select: none;
}
.stream-head { flex: none; padding: 6px var(--pad) 12px; border-bottom: 1px solid var(--border-hairline); }
.title-row, .tools, .search, .unread-filter, .bulk, .line, .meta, .retry, .otp, .scope button {
  display: flex; align-items: center;
}
.title-row { margin: 0 -10px 6px; min-height: 50px; }
.title-row h1 { font-size: 24px; line-height: 1.3; font-weight: 660; letter-spacing: -.025em; margin-left: 4px; }
.total { margin-left: 9px; font-size: 13px; font-variant-numeric: tabular-nums; color: var(--text-secondary); }
.icon-btn { width: 44px; height: 44px; flex: none; align-items: center; justify-content: center; border-radius: 50%; color: var(--text-secondary); }
.icon-btn svg { margin: auto; }
.profile {
  display: inline-grid; place-items: center; width: 32px; height: 32px; background: var(--btn-primary-bg);
  color: var(--btn-primary-text); font-weight: 600; font-size: 14px; border-radius: 50%;
}
.scope button { max-width: 100%; min-height: 40px; gap: 6px; font-size: 13px; color: var(--tint); }
.tools { gap: 8px; margin-right: -10px; }
.search, .unread-filter { height: 44px; gap: 8px; background: var(--bg-input); border-radius: var(--corner); color: var(--text-secondary); }
.search { min-width: 0; flex: 1; padding-left: 13px; }
.search:focus-within { box-shadow: inset 0 0 0 1.5px var(--tint); }
.search svg, .scope svg, .clip { flex: none; }
.search input { width: 100%; min-width: 0; height: 100%; background: transparent; color: var(--text-primary); outline: none; font-size: 15px; }
.search input::placeholder { color: var(--text-secondary); }
.search input::-webkit-search-cancel-button { display: none; }
.unread-filter { padding: 0 12px; font-size: 14px; gap: 5px; font-weight: 550; }
.unread-filter[aria-pressed="true"] { background: var(--btn-primary-bg); color: var(--btn-primary-text); }
.bulk { flex-wrap: wrap; justify-content: space-between; gap: 4px; padding-top: 10px; }
.bulk button { min-height: 44px; display: flex; gap: 6px; align-items: center; font-size: 14px; }
.bulk button:last-child { color: var(--accent-rose); }
button:disabled { opacity: .5; }
button:focus-visible { outline: 2px solid var(--tint); outline-offset: -3px; }
button:active { opacity: .7; }
.messages { flex: 1; min-height: 0; overflow: auto; overscroll-behavior: contain; padding-bottom: 8px; }
.message { position: relative; display: flow-root; }
.message::after {
  content: ""; position: absolute; bottom: 0; left: calc(var(--pad) + 54px); right: var(--pad);
  height: 1px; background: var(--border-hairline);
}
.message.selected { background: var(--bg-active); }
.open-mail { display: flex; width: 100%; padding: 16px var(--pad); text-align: left; align-items: flex-start; gap: 13px; }
.monogram {
  width: 41px; height: 41px; margin-top: 2px; position: relative; flex: none;
  display: grid; place-items: center; font-weight: 600; font-size: 16px; border-radius: 50%;
}
.tone-0 { background: #dfe6fc; color: #304981; }
.tone-1 { background: #d3eae2; color: #195b4d; }
.tone-2 { background: #f7dfd2; color: #963d22; }
.tone-3 { background: #e8e0fa; color: #5f448c; }
.tone-4 { background: #f6eac6; color: #77520f; }
html:is([data-theme="night"], [data-theme="espresso"], [data-theme="obsidian"], [data-theme="cupertino-dark"]) .monogram {
  color: var(--text-primary); background: var(--bg-pill); border: 1px solid var(--border-strong);
}
.unread .monogram::after {
  content: ""; position: absolute; top: 0; right: 0; width: 10px; height: 10px; border-radius: 50%;
  background: var(--accent-blue); box-shadow: 0 0 0 2px var(--bg-sheet);
}
.mail-lines { min-width: 0; flex: 1; }
.line { gap: 8px; }
.sender { font-size: 16px; font-weight: 550; flex: 1; }
time, .meta, .clip { font-size: 12px; color: var(--text-secondary); font-variant-numeric: tabular-nums; }
.subject, .preview { display: block; margin: 2px 32px 0 0; font-size: 14px; line-height: 1.5; }
.preview { color: var(--text-secondary); }
.unread .sender { font-weight: 700; }
.unread .subject { font-weight: 600; }
.meta { gap: 6px; margin-top: 6px; overflow: hidden; padding-right: 24px; }
.tag { padding: 1px 6px; background: var(--bg-pill); border-radius: 5px; }
.star { position: absolute; top: 38px; right: calc(var(--pad) - 12px); }
.star[aria-pressed="true"] { color: var(--accent-amber); }
.otp {
  gap: 8px; margin: -10px 0 8px calc(var(--pad) + 54px); min-height: 44px; padding: 0 12px;
  color: var(--tint); background: var(--bg-pill); font: 600 16px ui-monospace, monospace;
  letter-spacing: .09em; border-radius: var(--corner); position: relative;
}
.empty { padding: 16% 24px 0; display: grid; justify-items: center; gap: 12px; color: var(--text-secondary); }
.empty svg { opacity: .65; }
.empty button, .retry button, .load-more { min-height: 48px; color: var(--tint); font-size: 14px; padding: 0 12px; }
.retry { justify-content: center; gap: 8px; font-size: 14px; color: var(--text-secondary); }
.load-more { display: block; margin: 0 auto; }
.dock {
  flex: none; align-items: center; gap: 4px; border-top: 1px solid var(--border-hairline);
  background: var(--bg-sheet); padding: 6px 14px calc(6px + env(safe-area-inset-bottom, 0px)) 8px;
}
.dock button {
  flex: 1; min-width: 0; height: 56px; font-size: 12px; font-weight: 500; display: flex;
  flex-direction: column; align-items: center; justify-content: center; gap: 4px; color: var(--text-secondary);
}
.nav-icon { position: relative; }
.dock button[aria-current] { color: var(--tint); font-weight: 650; }
.dock button[aria-current] svg { stroke-width: 2.5; }
.badge {
  position: absolute; left: 14px; top: -5px; min-width: 16px; line-height: 16px; padding: 0 4px;
  border-radius: 9px; color: #fff; background: #c43643; box-shadow: 0 0 0 2px var(--bg-sheet); font-size: 10px;
}
.dock .write {
  flex: none; flex-direction: row; padding: 0 14px; gap: 6px; font-size: 14px; height: 48px;
  border-radius: var(--corner); color: var(--btn-primary-text); background: var(--btn-primary-bg);
}
html[data-edition="editorial"] .stream { --corner: 4px; }
html[data-edition="editorial"] .stream-head { border-bottom-color: var(--border-strong); }
html[data-edition="apple"] .stream { --corner: 15px; }
html[data-edition="decode"] .monogram { border-radius: 9px; font-family: ui-monospace, monospace; }
@media (max-width: 1023px) { .dock { display: flex; } }
@media (min-width: 1024px) {
  .stream { --pad: 13px; border-right: 1px solid var(--border-hairline); }
  .title-row { margin-left: 0; }
  .title-row h1 { font-size: 19px; }
  .search { padding-left: 9px; gap: 5px; }
  .unread-filter { padding: 0 8px; }
}
@media (max-width: 359px) {
  .stream { --pad: 12px; }
  .dock { padding-left: 4px; padding-right: 8px; }
  .dock .write { padding: 0 10px; }
  .unread-filter { padding: 0 9px; }
  .title-row h1 { font-size: 21px; }
  .total { margin-left: 5px; font-size: 12px; }
}
@media (max-height: 480px) and (max-width: 1023px) {
  .title-row { min-height: 44px; margin-bottom: 0; }
  .stream-head { padding-top: 0; padding-bottom: 6px; }
  .dock { padding-top: 2px; padding-bottom: 2px; }
  .dock button { height: 44px; }
  .stream:has(.search input:focus) .dock { display: none; }
}
@media (hover: hover) {
  .open-mail:hover, .icon-btn:hover, .bulk button:hover { background: var(--bg-hover); }
}
</style>
