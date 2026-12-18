<script setup>
import { ref, computed } from 'vue'
import { useMailStore } from '../stores/mail'
import PrismWordmark from './PrismWordmark.vue'
import {
  Plus, X, Inbox, Star, Send, FileText, Trash2,
  ChevronRight, ShieldCheck, SlidersHorizontal,
  Check, RefreshCw, KeyRound, Settings, CalendarPlus, Users, History, MoreHorizontal, Copy
} from 'lucide-vue-next'
import { remainingInfo, formatExpiry } from '../utils/tempMailbox.js'

const store = useMailStore()

const collapsedGroups = ref(new Set())
const syncingMailboxIds = ref(new Set())

// Editorial Micro-Modals
const showNewLabelModal = ref(false)
const newLabelName = ref('')
const assignNewLabelToEdit = ref(false)

const newMailboxDomain = ref(null)
const newMailboxPrefix = ref('')
const newMailboxNote = ref('')

const editingMailbox = ref(null)
const editForm = ref({ label_ids: [] })

// Drag & Drop State
const dragMode = ref(null) // 'group' | 'mailbox' | null
const draggingGroupId = ref(null)
const groupDropTargetId = ref(null)
const groupDropPosition = ref(null) // 'before' | 'after' | null
const dragOverGroupId = ref(null)
const draggingMailboxId = ref(null)
const draggingSourceGroupId = ref(null)
const mailboxDropTargetKey = ref(null)
const mailboxDropPosition = ref(null) // 'before' | 'after' | null
const pendingDropAction = ref(null)
let currentDragPayload = null

const folderItems = computed(() => [
  { id: 'inbox', code: '01', label: '收件箱', icon: Inbox, count: store.folderCounts.inbox, primary: true },
  { id: 'starred', code: '02', label: '星标邮件', icon: Star, count: store.folderCounts.starred },
  { id: 'sent', code: '03', label: '已发送', icon: Send, count: store.folderCounts.sent },
  { id: 'drafts', code: '04', label: '草稿箱', icon: FileText, count: store.folderCounts.drafts },
  { id: 'trash', code: '05', label: '废纸篓', icon: Trash2, count: store.folderCounts.trash }
])

const isCollapsed = (groupId) => collapsedGroups.value.has(groupId)
const toggleGroupCollapse = (groupId) => {
  if (collapsedGroups.value.has(groupId)) {
    collapsedGroups.value.delete(groupId)
  } else {
    collapsedGroups.value.add(groupId)
  }
}

const displayGroups = computed(() => {
  if (store.groupedData && store.groupedData.groups) {
    return store.groupedData.groups
  }
  return store.domains.map(d => ({
    group_id: `domain_${d.id}`,
    name: `@${d.name}`,
    domain_id: d.id,
    is_external: d.is_external,
    unread_count: d.unread_count || 0,
    mailboxes: (d.mailboxes || []).map(m => ({ ...m, domain_name: d.name }))
  }))
})

const availableLabels = computed(() => {
  if (store.mailboxLabels && store.mailboxLabels.length > 0) {
    return store.mailboxLabels
  }
  if (store.groupedData?.groups) {
    return store.groupedData.groups
      .filter(g => g.label_id && g.label_id !== 0)
      .map(g => ({ id: g.label_id, name: g.name }))
  }
  return []
})

const formatMailboxLabel = (mb) => {
  if (mb.is_external) {
    const hasCustomName = mb.name && mb.name !== mb.prefix && mb.name !== mb.address
    return hasCustomName ? `${mb.address} · ${mb.name}` : mb.address
  }
  if (mb.is_temp && mb.name && mb.name !== mb.prefix) {
    return `${mb.name} · ${mb.prefix}`
  }
  return mb.name && mb.name !== mb.prefix ? `${mb.prefix} · ${mb.name}` : mb.prefix
}

// Identity byline & role-aware routes into /account
const roleLabel = computed(() => (store.isAdmin ? '管理员' : '成员'))
const identityInitial = computed(() => (store.identityLabel || '·').trim().charAt(0).toUpperCase())
const accountLinks = computed(() =>
  store.isAdmin
    ? [
        { href: '/account#members', label: '成员管理' },
        { href: '/account', label: '账户' }
      ]
    : [
        { href: '/account', label: '账户' },
        { href: '/account#history', label: '历史临时邮箱' }
      ]
)

const rowMenu = ref(null)

const openRowMenu = (event, mb) => {
  const rect = event.currentTarget?.getBoundingClientRect?.()
  const menuW = 160
  const menuH = 220
  const vw = window.innerWidth || 390
  const vh = window.innerHeight || 844
  const rawX = rect ? rect.right - menuW : 16
  const rawY = rect ? rect.bottom + 4 : 120
  rowMenu.value = {
    mb,
    x: Math.max(10, Math.min(rawX, vw - menuW - 10)),
    y: Math.max(10, rawY + menuH > vh ? (rect ? rect.top - menuH - 4 : vh - menuH - 10) : rawY)
  }
}

const closeRowMenu = () => {
  rowMenu.value = null
}

const runRowAction = async (fn) => {
  const mb = rowMenu.value?.mb
  rowMenu.value = null
  if (mb) await fn(mb)
}

const tempQuotaText = computed(() => {
  const quota = Number(store.tempUsage?.quota) || 0
  if (!quota) return ''
  return `${Number(store.tempUsage?.active_count) || 0}/${quota}`
})

const ttlOf = (mb) => (mb?.is_temp ? remainingInfo(mb.expires_at, store.nowTick) : null)
const ttlTitle = (mb) => {
  const exact = formatExpiry(mb.expires_at)
  return exact ? `临时邮箱 · ${exact} 到期` : '临时邮箱'
}

const handleRenew = async (mb) => {
  try {
    await store.renewTempMailbox(mb.id)
  } catch {}
}

const grantFor = (domainId) => store.tempGrants.find(g => g.domain_id === domainId) || null

/** What the "+" on a domain header does for this account (null = hide it). */
const groupAddAction = (grp) => {
  if (!grp.domain_id) return null
  if (grp.is_external) {
    return store.capabilities.can_add_external
      ? { title: '添加外部邮箱', run: () => store.openExternalModal() }
      : null
  }
  if (store.capabilities.can_create_permanent_mailbox) {
    return { title: '在此域名下创建邮箱', run: () => openAddMailboxModal(grp.domain_id) }
  }
  if (store.canCreateTemp && grantFor(grp.domain_id)) {
    return {
      title: '在此域名下新建临时邮箱',
      run: () => store.openTempModal({ domain_id: grp.domain_id })
    }
  }
  return null
}

const handleSyncExternal = async (mb) => {
  if (syncingMailboxIds.value.has(mb.id)) return
  syncingMailboxIds.value.add(mb.id)
  try {
    const res = await store.syncExternalMailbox(mb.id)
    const syncStatus = String(res?.sync_status || '')
    if (res?.status === 'error' || syncStatus.startsWith('error')) {
      const reason = res?.detail || res?.error || syncStatus.replace(/^error:\s*/i, '') || '请检查授权密码'
      store.notify(`同步异常: ${reason}`, 'error')
    } else {
      store.notify(`${mb.address} 已同步`, 'success')
    }
  } catch (err) {
    store.notify(`同步失败: ${err.message}`, 'error')
  } finally {
    syncingMailboxIds.value.delete(mb.id)
  }
}

const isGroupSelected = (grp) => {
  if (store.selectedMailboxId || store.selectedSmartFilter) return false
  return Boolean(
    (store.groupingMode === 'tags' && grp.label_id !== undefined && store.selectedLabelId === grp.label_id) ||
    (grp.domain_id && store.selectedDomainId === grp.domain_id)
  )
}

const handleSelectGroup = (grp) => {
  if (store.groupingMode === 'tags') {
    store.selectScope({ labelId: grp.label_id })
  } else if (grp.domain_id) {
    store.selectScope({ domainId: grp.domain_id })
  } else {
    store.selectScope({ domainId: null, mailboxId: null })
  }
}

const handleSelectMailbox = (mb) => {
  store.selectScope({
    domainId: mb.domain_id || null,
    mailboxId: mb.id,
    labelId: store.selectedLabelId,
    smartFilter: store.selectedSmartFilter
  })
}

const handleSelectFolder = (folderId) => {
  if (store.selectedFolder === folderId && folderId === 'inbox' && store.hasActiveScope) {
    store.selectScope({ domainId: null, mailboxId: null, labelId: null, smartFilter: null })
  } else {
    store.selectedFolder = folderId
    store.isMobileNavOpen = false
    if (typeof window !== 'undefined' && window.innerWidth < 1024) {
      store.closeMail()
    }
    store.fetchMails()
  }
}

const openDomainDns = (domainId) => {
  const dom = store.domains.find(d => d.id === domainId)
  if (dom) {
    store.activeDomainDns = dom
    store.isMobileNavOpen = false
  }
}

const openAddMailboxModal = (domainId) => {
  const dom = store.domains.find(d => d.id === domainId)
  if (!dom) return
  newMailboxDomain.value = dom
  newMailboxPrefix.value = ''
  newMailboxNote.value = ''
}

const submitAddMailbox = async () => {
  const pfx = newMailboxPrefix.value.trim()
  if (!pfx || !newMailboxDomain.value) return
  const note = newMailboxNote.value.trim() || pfx
  try {
    await store.createMailbox(newMailboxDomain.value.id, pfx, note)
    newMailboxDomain.value = null
  } catch {}
}

const openNewLabelModal = (fromEditModal = false) => {
  assignNewLabelToEdit.value = fromEditModal
  newLabelName.value = ''
  showNewLabelModal.value = true
}

const submitCreateLabel = async () => {
  const name = newLabelName.value.trim()
  if (!name) return
  try {
    const created = await store.createMailboxLabel(name, '')
    if (assignNewLabelToEdit.value && created?.id && editingMailbox.value) {
      editForm.value.label_ids.push(created.id)
    }
    showNewLabelModal.value = false
  } catch {}
}

const handleDeleteLabel = async (grp) => {
  const ok = await store.askConfirm({
    title: '移除分组',
    message: `确定移除「${grp.name}」吗？组内邮箱不会被删除。`,
    confirmText: '移除',
    danger: true
  })
  if (ok) {
    try {
      await store.deleteMailboxLabel(grp.label_id)
    } catch {}
  }
}

const handleDeleteMailbox = async (mb) => {
  const ok = await store.askConfirm({
    title: '删除邮箱',
    message: `确定删除 ${mb.address} 吗？`,
    confirmText: '删除',
    danger: true
  })
  if (ok) {
    try {
      await store.deleteMailbox(mb.id)
    } catch {}
  }
}

// Drag & Drop Reordering & Categorization
let dragBlockedByControl = false

const markRowPointerTarget = (evt) => {
  dragBlockedByControl = Boolean(evt.target?.closest?.('button, a, input'))
}

const canDragDesktop = () => typeof window !== 'undefined' && window.innerWidth >= 1024

const canReorderGroup = (grp) => {
  return canDragDesktop() && store.groupingMode === 'tags' && Boolean(grp.label_id && grp.label_id !== 0)
}

const resetDragState = () => {
  dragBlockedByControl = false
  dragMode.value = null
  draggingGroupId.value = null
  groupDropTargetId.value = null
  groupDropPosition.value = null
  dragOverGroupId.value = null
  draggingMailboxId.value = null
  draggingSourceGroupId.value = null
  mailboxDropTargetKey.value = null
  mailboxDropPosition.value = null
  currentDragPayload = null
}

const handleGroupDragStart = (evt, grp) => {
  if (dragBlockedByControl || !canReorderGroup(grp)) {
    dragBlockedByControl = false
    evt.preventDefault()
    return
  }
  dragMode.value = 'group'
  draggingGroupId.value = grp.group_id
  evt.dataTransfer.effectAllowed = 'move'
  evt.dataTransfer.setData('text/plain', JSON.stringify({
    type: 'group',
    groupId: grp.group_id,
    labelId: grp.label_id
  }))
}

const handleMailboxDragStart = (evt, mb, grp) => {
  if (dragBlockedByControl) {
    dragBlockedByControl = false
    evt.preventDefault()
    return
  }
  evt.stopPropagation()
  const sourceLabelId = grp.label_id !== undefined ? grp.label_id : null
  dragMode.value = 'mailbox'
  draggingMailboxId.value = mb.id
  draggingSourceGroupId.value = grp.group_id
  currentDragPayload = { mailbox: mb, sourceGroupId: grp.group_id, sourceLabelId }
  evt.dataTransfer.setData('text/plain', JSON.stringify({
    type: 'mailbox',
    mailboxId: mb.id,
    sourceGroupId: grp.group_id,
    sourceLabelId
  }))
  evt.dataTransfer.effectAllowed = 'copyMove'
}

const handleMailboxDragOver = (evt, mb, grp) => {
  if (dragMode.value !== 'mailbox') return
  if (draggingSourceGroupId.value === grp.group_id) {
    evt.preventDefault()
    evt.stopPropagation()
    dragOverGroupId.value = null
    if (mb.id === draggingMailboxId.value) {
      mailboxDropTargetKey.value = null
      mailboxDropPosition.value = null
      return
    }
    const rect = evt.currentTarget.getBoundingClientRect()
    mailboxDropTargetKey.value = `${grp.group_id}_${mb.id}`
    mailboxDropPosition.value = evt.clientY < (rect.top + rect.height / 2) ? 'before' : 'after'
    evt.dataTransfer.dropEffect = 'move'
  } else {
    mailboxDropTargetKey.value = null
    mailboxDropPosition.value = null
  }
}

const handleMailboxDragLeave = (evt, mb, grp) => {
  if (evt.currentTarget.contains(evt.relatedTarget)) return
  const key = `${grp.group_id}_${mb.id}`
  if (mailboxDropTargetKey.value === key) {
    mailboxDropTargetKey.value = null
    mailboxDropPosition.value = null
  }
}

const handleMailboxDrop = async (evt, targetMb, grp) => {
  if (dragMode.value !== 'mailbox' || draggingSourceGroupId.value !== grp.group_id) return
  evt.preventDefault()
  evt.stopPropagation()
  const sourceMbId = draggingMailboxId.value
  const pos = mailboxDropPosition.value || 'after'
  resetDragState()
  if (!sourceMbId || sourceMbId === targetMb.id) return

  const ids = (grp.mailboxes || []).map(m => m.id)
  const fromIdx = ids.indexOf(sourceMbId)
  if (fromIdx === -1) return
  ids.splice(fromIdx, 1)
  const toIdx = ids.indexOf(targetMb.id)
  if (toIdx === -1) return
  const insertIdx = pos === 'before' ? toIdx : toIdx + 1
  ids.splice(insertIdx, 0, sourceMbId)

  await store.reorderGroupMailboxes({
    groupId: grp.group_id,
    labelId: grp.label_id !== undefined ? grp.label_id : null,
    domainId: grp.domain_id ?? null,
    mailboxIds: ids
  })
}

const handleGroupDragOver = (evt, grp) => {
  evt.preventDefault()
  if (dragMode.value === 'group') {
    if (!canReorderGroup(grp) || grp.group_id === draggingGroupId.value) {
      groupDropTargetId.value = null
      groupDropPosition.value = null
      return
    }
    const rect = evt.currentTarget.getBoundingClientRect()
    const thresholdY = rect.top + Math.min(rect.height / 2, 18)
    groupDropTargetId.value = grp.group_id
    groupDropPosition.value = evt.clientY < thresholdY ? 'before' : 'after'
  } else if (dragMode.value === 'mailbox') {
    if (draggingSourceGroupId.value === grp.group_id) {
      dragOverGroupId.value = null
    } else if (store.groupingMode === 'tags' && grp.label_id !== undefined) {
      dragOverGroupId.value = grp.group_id
    }
  }
}

const handleGroupDragLeave = (evt, grp) => {
  if (evt.currentTarget.contains(evt.relatedTarget)) return
  if (dragMode.value === 'group' && groupDropTargetId.value === grp.group_id) {
    groupDropTargetId.value = null
    groupDropPosition.value = null
  } else if (dragMode.value === 'mailbox' && dragOverGroupId.value === grp.group_id) {
    dragOverGroupId.value = null
  }
}

const handleDrop = async (evt, grp) => {
  evt.preventDefault()

  if (dragMode.value === 'group') {
    const sourceId = draggingGroupId.value
    const pos = groupDropPosition.value || 'after'
    resetDragState()
    if (!sourceId || !canReorderGroup(grp) || sourceId === grp.group_id) return

    const reorderable = displayGroups.value.filter(g => g.label_id && g.label_id !== 0)
    const fromIdx = reorderable.findIndex(g => g.group_id === sourceId)
    if (fromIdx === -1) return
    const [moved] = reorderable.splice(fromIdx, 1)
    const targetIdx = reorderable.findIndex(g => g.group_id === grp.group_id)
    if (targetIdx === -1) return
    const insertIdx = pos === 'before' ? targetIdx : targetIdx + 1
    reorderable.splice(insertIdx, 0, moved)

    await store.reorderMailboxLabels(reorderable.map(g => g.label_id))
    return
  }

  dragOverGroupId.value = null
  if (!currentDragPayload) {
    try {
      const raw = evt.dataTransfer.getData('text/plain')
      if (raw) {
        const parsed = JSON.parse(raw)
        if (parsed.type === 'mailbox' || parsed.mailboxId) {
          const mb = store.allMailboxes.find(m => m.id === parsed.mailboxId)
          if (mb) {
            currentDragPayload = {
              mailbox: mb,
              sourceGroupId: parsed.sourceGroupId ?? null,
              sourceLabelId: parsed.sourceLabelId !== undefined ? parsed.sourceLabelId : null
            }
          }
        }
      }
    } catch {}
  }
  const payload = currentDragPayload
  resetDragState()
  if (!payload) return
  if (
    payload.sourceGroupId === grp.group_id ||
    (payload.sourceLabelId !== null && grp.label_id !== undefined && payload.sourceLabelId === grp.label_id)
  ) {
    const ids = (grp.mailboxes || []).map(m => m.id)
    const fromIdx = ids.indexOf(payload.mailbox.id)
    if (fromIdx > 0) {
      ids.splice(fromIdx, 1)
      ids.unshift(payload.mailbox.id)
      await store.reorderGroupMailboxes({
        groupId: grp.group_id,
        labelId: grp.label_id !== undefined ? grp.label_id : null,
        domainId: grp.domain_id ?? null,
        mailboxIds: ids
      })
    }
    return
  }
  if (store.groupingMode !== 'tags' || grp.label_id === undefined) return
  pendingDropAction.value = {
    mailbox: payload.mailbox,
    sourceLabelId: payload.sourceLabelId,
    targetGroup: grp
  }
}

const executeDropAction = async (mode) => {
  if (!pendingDropAction.value) return
  const { mailbox, sourceLabelId, targetGroup } = pendingDropAction.value
  let labelIds = [...(mailbox.labels ? mailbox.labels.map(l => l.id) : mailbox.label_ids || [])]
  if (mode === 'move') {
    if (sourceLabelId) {
      labelIds = labelIds.filter(id => id !== sourceLabelId)
    }
    if (targetGroup.label_id && targetGroup.label_id !== 0 && !labelIds.includes(targetGroup.label_id)) {
      labelIds.push(targetGroup.label_id)
    }
  } else if (mode === 'copy') {
    if (targetGroup.label_id && targetGroup.label_id !== 0 && !labelIds.includes(targetGroup.label_id)) {
      labelIds.push(targetGroup.label_id)
    }
  }
  try {
    await store.updateMailboxMetadata(mailbox.id, { label_ids: labelIds })
    store.notify(`已更新 ${mailbox.address} 所属分组`, 'success')
    pendingDropAction.value = null
  } catch {}
}

const openMailboxSettings = (mb) => {
  editingMailbox.value = mb
  const ids = mb.label_ids || (mb.labels ? mb.labels.map(l => l.id) : [])
  editForm.value = {
    label_ids: [...ids]
  }
}

const toggleEditLabel = (labelId) => {
  const idx = editForm.value.label_ids.indexOf(labelId)
  if (idx > -1) {
    editForm.value.label_ids.splice(idx, 1)
  } else {
    editForm.value.label_ids.push(labelId)
  }
}

const saveMailboxSettings = async () => {
  if (editingMailbox.value) {
    try {
      await store.updateMailboxMetadata(editingMailbox.value.id, {
        label_ids: editForm.value.label_ids
      })
      store.notify('邮箱设置已保存', 'success')
      editingMailbox.value = null
    } catch {}
  }
}
</script>

<template>
  <aside
    class="flex-shrink-0 flex flex-col select-none bg-[var(--bg-linen)] border-r border-[var(--rule-faint)] overflow-hidden"
  >
    <!-- Mobile Drawer Header -->
    <div class="lg:hidden h-11 px-3.5 border-b border-[var(--rule-medium)] flex items-center justify-between flex-shrink-0">
      <PrismWordmark class="h-[17px] w-auto text-[var(--ink-primary)]" />
      <button
        type="button"
        @click="store.isMobileNavOpen = false"
        class="h-7 w-7 ed-btn-outline flex items-center justify-center text-[var(--ink-muted)] hover:text-[var(--ink-primary)]"
        title="收起目录"
      >
        <X class="w-3.5 h-3.5" />
      </button>
    </div>

    <!-- Scrollable Architectural Index -->
    <div class="flex-1 overflow-y-auto py-3.5 space-y-5">
      <!-- SECTION 01: ARCHIVE FOLDERS -->
      <section>
        <div class="px-3.5 pb-2 flex items-center justify-between border-b border-[var(--rule-faint)]">
          <span class="ed-rubric">邮箱目录</span>
        </div>

        <nav class="mt-1">
          <button
            v-for="item in folderItems"
            :key="item.id"
            @click="handleSelectFolder(item.id)"
            :class="[
              'w-full h-8 px-3.5 flex items-center justify-between text-[12.5px] transition relative border-l-[2.5px]',
              store.selectedFolder === item.id && !store.hasActiveScope
                ? 'border-[var(--accent-vermilion)] bg-[var(--bg-active)] text-[var(--ink-primary)] font-medium'
                : store.selectedFolder === item.id
                  ? 'border-[var(--ink-primary)] bg-[var(--bg-subtle)] text-[var(--ink-primary)] font-medium'
                  : 'border-transparent text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--ink-primary)]'
            ]"
          >
            <span class="flex items-center gap-2.5 min-w-0">
              <component
                :is="item.icon"
                :class="[
                  'w-3.5 h-3.5 stroke-[1.6]',
                  store.selectedFolder === item.id
                    ? 'text-[var(--accent-vermilion)]'
                    : 'text-[var(--ink-muted)]'
                ]"
              />
              <span class="truncate">{{ item.label }}</span>
            </span>

            <span
              v-if="item.count"
              :class="[
                'text-[11px] font-mono tabular-nums',
                item.primary && store.selectedFolder === item.id
                  ? 'text-[var(--accent-vermilion)] font-semibold'
                  : 'text-[var(--ink-muted)]'
              ]"
            >
              {{ item.count }}
            </span>
          </button>
        </nav>
      </section>

      <!-- SECTION 02: BUSINESS MATRIX / DOMAIN ASSETS -->
      <section>
        <div class="px-3.5 pb-2 border-b border-[var(--rule-faint)] space-y-2">
          <div class="flex items-center justify-between">
            <span class="ed-rubric">
              {{ store.groupingMode === 'tags' ? '邮箱分组' : '域名列表' }}
            </span>

            <div class="flex items-center gap-1">
              <button
                v-if="store.capabilities.can_add_external"
                @click="store.openExternalModal()"
                class="px-1.5 py-0.5 text-[10.5px] font-mono text-[var(--ink-muted)] hover:text-[var(--accent-vermilion)] hover:bg-[var(--bg-hover)] rounded-[2px] transition"
                title="添加外部邮箱"
              >
                +外部
              </button>
              <button
                v-if="store.groupingMode === 'tags' || store.capabilities.can_manage_domains"
                @click="store.groupingMode === 'tags' ? openNewLabelModal(false) : (store.isDomainModalOpen = true, store.isMobileNavOpen = false)"
                class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] hover:bg-[var(--bg-hover)] rounded-[2px] transition"
                :title="store.groupingMode === 'tags' ? '新建分组' : '添加域名'"
              >
                <Plus class="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <!-- Architectural Segmented Mode Switch -->
          <div class="grid grid-cols-2 border border-[var(--rule-medium)] rounded-[2px] p-[3px] gap-0.5 bg-[var(--bg-subtle)] text-[11px]">
            <button
              @click="store.switchGroupingMode('tags')"
              :class="[
                'py-1 text-center transition rounded-[1px]',
                store.groupingMode === 'tags'
                  ? 'bg-[var(--ink-primary)] text-[var(--bg-salon)] font-medium'
                  : 'text-[var(--ink-muted)] hover:text-[var(--ink-primary)]'
              ]"
            >
              分组
            </button>
            <button
              @click="store.switchGroupingMode('domain_first')"
              :class="[
                'py-1 text-center transition rounded-[1px]',
                store.groupingMode === 'domain_first'
                  ? 'bg-[var(--ink-primary)] text-[var(--bg-salon)] font-medium'
                  : 'text-[var(--ink-muted)] hover:text-[var(--ink-primary)]'
              ]"
            >
              域名
            </button>
          </div>
        </div>

        <!-- Editorial vermilion-tinted stamp bar for temp mailbox creation -->
        <div v-if="store.canCreateTemp" class="px-3.5 pt-2 pb-1">
          <button
            type="button"
            @click="store.openTempModal()"
            class="ed-temp-entry w-full h-[30px] px-2.5 rounded-[2px] border border-[var(--accent-vermilion-border)] bg-[var(--accent-vermilion-soft)] hover:bg-[var(--bg-hover)] flex items-center justify-between gap-2 text-[12px] font-medium text-[var(--ink-primary)] transition"
            title="新建一个会自动到期的临时邮箱 (T)"
          >
            <span class="flex items-center gap-1.5 min-w-0">
              <Plus class="w-3.5 h-3.5 flex-shrink-0 text-[var(--accent-vermilion)] stroke-[2]" />
              <span class="truncate">新建临时邮箱</span>
            </span>
            <span
              v-if="!store.isAdmin && tempQuotaText"
              class="flex-shrink-0 font-mono text-[10.5px] tabular-nums text-[var(--ink-muted)]"
              :title="`已用 ${tempQuotaText} 个临时邮箱名额`"
            >
              {{ tempQuotaText }}
            </span>
          </button>
        </div>

        <!-- Group / Domain Tree -->
        <div class="mt-1.5">
          <div
            v-for="grp in displayGroups"
            :key="grp.group_id"
            class="relative"
            @dragover.prevent="handleGroupDragOver($event, grp)"
            @dragleave="handleGroupDragLeave($event, grp)"
            @drop="handleDrop($event, grp)"
          >
            <!-- Vermilion Reorder Indicator (Before) -->
            <div
              v-if="dragMode === 'group' && groupDropTargetId === grp.group_id && groupDropPosition === 'before'"
              class="absolute top-0 left-3 right-3 h-[2px] bg-[var(--accent-vermilion)] z-20 pointer-events-none"
            />

            <!-- Group Header Row -->
            <div
              :draggable="canReorderGroup(grp)"
              @mousedown="markRowPointerTarget($event)"
              @dragstart="handleGroupDragStart($event, grp)"
              @dragend="resetDragState"
              @click="handleSelectGroup(grp)"
              :class="[
                'h-8 px-3 flex items-center justify-between cursor-pointer transition group/hdr border-l-[2.5px]',
                dragOverGroupId === grp.group_id
                  ? 'border-[var(--accent-vermilion)] bg-[var(--accent-vermilion-soft)] ring-1 ring-inset ring-[var(--accent-vermilion-border)]'
                  : isGroupSelected(grp)
                    ? 'border-[var(--accent-vermilion)] bg-[var(--bg-active)] text-[var(--ink-primary)] font-medium'
                    : 'border-transparent text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)] hover:text-[var(--ink-primary)]',
                draggingGroupId === grp.group_id ? 'opacity-40' : ''
              ]"
            >
              <div class="flex items-center gap-1.5 min-w-0">
                <button
                  @click.stop="toggleGroupCollapse(grp.group_id)"
                  class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] transition flex-shrink-0"
                >
                  <ChevronRight
                    :class="[
                      'w-3.5 h-3.5 transition-transform duration-150',
                      !isCollapsed(grp.group_id) ? 'rotate-90' : ''
                    ]"
                  />
                </button>
                <span class="text-[12.5px] truncate">{{ grp.name }}</span>
                <span class="text-[10px] font-mono tabular-nums text-[var(--ink-faint)]">
                  [{{ grp.mailboxes?.length || 0 }}]
                </span>
              </div>

              <div class="flex items-center gap-1 flex-shrink-0">
                <button
                  v-if="grp.domain_id && !grp.is_external && store.capabilities.can_manage_domains"
                  @click.stop="openDomainDns(grp.domain_id)"
                  class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--accent-forest)] opacity-0 group-hover/hdr:opacity-100 ed-touch-show transition"
                  title="查看 DNS 解析记录"
                >
                  <ShieldCheck class="w-3 h-3" />
                </button>
                <button
                  v-if="groupAddAction(grp)"
                  @click.stop="groupAddAction(grp).run()"
                  class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] opacity-0 group-hover/hdr:opacity-100 ed-touch-show transition"
                  :title="groupAddAction(grp).title"
                >
                  <Plus class="w-3 h-3" />
                </button>
                <button
                  v-if="store.groupingMode === 'tags' && grp.label_id && grp.label_id !== 0"
                  @click.stop="handleDeleteLabel(grp)"
                  class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--accent-vermilion)] opacity-0 group-hover/hdr:opacity-100 ed-touch-show transition"
                  title="移除此分组"
                >
                  <Trash2 class="w-3 h-3" />
                </button>
                <span
                  v-if="grp.unread_count"
                  class="text-[11px] font-mono tabular-nums text-[var(--accent-vermilion)] font-medium pl-0.5"
                >
                  {{ grp.unread_count }}
                </span>
              </div>
            </div>

            <!-- Nested Mailboxes along Architectural Vertical Rule -->
            <div
              v-if="grp.mailboxes && grp.mailboxes.length > 0 && !isCollapsed(grp.group_id)"
              class="ml-[21px] border-l border-[var(--rule-medium)] my-0.5"
            >
              <div
                v-for="mb in grp.mailboxes"
                :key="`${grp.group_id}_${mb.id}`"
                :draggable="canDragDesktop()"
                @mousedown="markRowPointerTarget($event)"
                @dragstart="handleMailboxDragStart($event, mb, grp)"
                @dragover="handleMailboxDragOver($event, mb, grp)"
                @dragleave="handleMailboxDragLeave($event, mb, grp)"
                @drop="handleMailboxDrop($event, mb, grp)"
                @dragend="resetDragState"
                @click.stop="handleSelectMailbox(mb)"
                :class="[
                  'ed-mb-row relative h-7 pl-2.5 pr-3 flex items-center justify-between text-[11.5px] cursor-pointer transition group/mb border-l-[2px] -ml-[1px]',
                  store.selectedMailboxId === mb.id
                    ? 'border-[var(--accent-vermilion)] bg-[var(--bg-active)] text-[var(--ink-primary)] font-medium'
                    : 'border-transparent text-[var(--ink-muted)] hover:bg-[var(--bg-hover)] hover:text-[var(--ink-primary)]',
                  draggingMailboxId === mb.id && draggingSourceGroupId === grp.group_id ? 'opacity-40' : ''
                ]"
                :title="mb.address"
              >
                <div
                  v-if="dragMode === 'mailbox' && mailboxDropTargetKey === `${grp.group_id}_${mb.id}` && mailboxDropPosition === 'before'"
                  class="absolute top-0 left-0 right-2 h-[2px] bg-[var(--accent-vermilion)] z-20 pointer-events-none"
                />
                <div class="flex-1 flex items-center min-w-0">
                  <span
                    :class="[
                      'font-mono text-[11px] truncate min-w-0',
                      mb.unread_count && store.selectedMailboxId !== mb.id
                        ? 'text-[var(--ink-primary)] font-medium'
                        : ''
                    ]"
                  >
                    {{ formatMailboxLabel(mb) }}
                  </span>
                </div>

                <div class="flex items-center gap-0.5 flex-shrink-0 pl-1.5">
                  <span
                    v-if="mb.is_external && mb.sync_status && mb.sync_status.startsWith('error')"
                    class="text-[9.5px] font-mono px-1 border border-[var(--accent-vermilion-border)] bg-[var(--accent-vermilion-soft)] text-[var(--accent-vermilion)]"
                    :title="mb.sync_status"
                  >
                    异常
                  </span>
                  <button
                    v-if="mb.is_external"
                    @click.stop="handleSyncExternal(mb)"
                    class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] opacity-0 group-hover/mb:opacity-100 ed-touch-hide transition"
                    title="立即同步"
                  >
                    <RefreshCw :class="['w-2.5 h-2.5', { 'animate-spin': syncingMailboxIds.has(mb.id) }]" />
                  </button>
                  <button
                    v-if="mb.is_external"
                    @click.stop="store.openExternalModal(mb)"
                    class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] opacity-0 group-hover/mb:opacity-100 ed-touch-hide transition"
                    title="编辑连接凭据"
                  >
                    <KeyRound class="w-2.5 h-2.5" />
                  </button>
                  <button
                    v-if="mb.is_temp"
                    @click.stop="handleRenew(mb)"
                    :disabled="store.renewingMailboxId === mb.id"
                    class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--accent-ochre)] opacity-0 group-hover/mb:opacity-100 ed-touch-hide transition disabled:opacity-40"
                    title="续期临时邮箱"
                  >
                    <CalendarPlus :class="['w-2.5 h-2.5', { 'animate-pulse': store.renewingMailboxId === mb.id }]" />
                  </button>
                  <button
                    @click.stop="openMailboxSettings(mb)"
                    class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] opacity-0 group-hover/mb:opacity-100 ed-touch-hide transition"
                    title="所属分组设置"
                  >
                    <SlidersHorizontal class="w-2.5 h-2.5" />
                  </button>
                  <button
                    v-if="!mb.is_default && store.canDeleteMailbox(mb)"
                    @click.stop="handleDeleteMailbox(mb)"
                    class="p-0.5 text-[var(--ink-muted)] hover:text-[var(--accent-vermilion)] opacity-0 group-hover/mb:opacity-100 ed-touch-hide transition"
                    title="删除邮箱"
                  >
                    <Trash2 class="w-2.5 h-2.5" />
                  </button>
                  <span
                    v-if="ttlOf(mb)"
                    :class="['ed-ttl pl-1', ttlOf(mb).urgent ? 'ed-ttl--urgent' : '']"
                    :title="ttlTitle(mb)"
                  >
                    {{ ttlOf(mb).text }}
                  </span>
                  <span
                    v-if="mb.unread_count"
                    class="text-[10.5px] font-mono tabular-nums text-[var(--ink-primary)] font-semibold pl-1"
                  >
                    {{ mb.unread_count }}
                  </span>
                  <button
                    type="button"
                    @click.stop="openRowMenu($event, mb)"
                    class="ed-touch-only w-7 h-7 -mr-1.5 items-center justify-center rounded-[2px] text-[var(--ink-muted)] active:bg-[var(--bg-active)] transition"
                    title="更多操作"
                    aria-label="更多操作"
                  >
                    <MoreHorizontal class="w-3.5 h-3.5" />
                  </button>
                </div>
                <div
                  v-if="dragMode === 'mailbox' && mailboxDropTargetKey === `${grp.group_id}_${mb.id}` && mailboxDropPosition === 'after'"
                  class="absolute bottom-0 left-0 right-2 h-[2px] bg-[var(--accent-vermilion)] z-20 pointer-events-none"
                />
              </div>
            </div>

            <!-- Vermilion Reorder Indicator (After) -->
            <div
              v-if="dragMode === 'group' && groupDropTargetId === grp.group_id && groupDropPosition === 'after'"
              class="absolute bottom-0 left-3 right-3 h-[2px] bg-[var(--accent-vermilion)] z-20 pointer-events-none"
            />
          </div>
        </div>
      </section>

      <!-- SECTION 03: CONTENT TAGS -->
      <section v-if="store.tags && store.tags.length > 0">
        <div class="px-3.5 pb-1.5 flex items-center justify-between border-b border-[var(--rule-faint)]">
          <span class="ed-rubric">邮件标签</span>
        </div>
        <div class="mt-1">
          <button
            v-for="t in store.tags"
            :key="t.id"
            @click="store.selectScope({ tag: store.selectedTag === t.name ? null : t.name })"
            :class="[
              'w-full h-7 px-3.5 flex items-center gap-2 text-[12px] transition border-l-[2.5px]',
              store.selectedTag === t.name
                ? 'border-[var(--accent-vermilion)] bg-[var(--bg-active)] text-[var(--ink-primary)] font-medium'
                : 'border-transparent text-[var(--ink-secondary)] hover:bg-[var(--bg-hover)]'
            ]"
          >
            <span class="font-mono text-[11px] text-[var(--ink-muted)]">#</span>
            <span class="truncate">{{ t.name }}</span>
          </button>
        </div>
      </section>
    </div>

    <!-- Compact Single-Row Editorial Byline -->
    <div class="ed-byline min-h-[40px] pt-1 pb-[calc(0.25rem+env(safe-area-inset-bottom,0px))] px-3.5 border-t border-[var(--rule-medium)] flex items-center justify-between gap-1.5 flex-shrink-0">
      <a
        href="/account"
        class="flex-1 min-w-0 h-[30px] flex items-center gap-2 group"
        :title="`${store.identityLabel || '账户'}（前往账户）`"
      >
        <span
          class="h-[20px] w-[18px] flex-shrink-0 flex items-center justify-center font-display text-[13.5px] leading-none text-[var(--ink-primary)] border-b-[1.5px] border-[var(--accent-vermilion)]"
          aria-hidden="true"
        >{{ identityInitial }}</span>
        <span class="font-serif text-[12.5px] font-medium text-[var(--ink-primary)] group-hover:text-[var(--accent-vermilion)] transition truncate min-w-0">
          {{ store.identityLabel || '账户' }}
        </span>
        <span
          v-if="store.authMe"
          :class="[
            'flex-shrink-0 font-serif italic text-[11px]',
            store.isAdmin ? 'text-[var(--accent-vermilion)]' : 'text-[var(--ink-muted)]'
          ]"
        >{{ roleLabel }}</span>
      </a>
      <a
        v-if="store.authMe"
        :href="store.isAdmin ? '/account#members' : '/account#history'"
        class="w-[26px] h-[26px] flex-shrink-0 flex items-center justify-center text-[var(--ink-muted)] hover:text-[var(--accent-vermilion)] hover:bg-[var(--bg-hover)] rounded-[2px] transition"
        :title="store.isAdmin ? '成员管理' : '历史临时邮箱'"
        :aria-label="store.isAdmin ? '成员管理' : '历史临时邮箱'"
      >
        <Users v-if="store.isAdmin" class="w-3.5 h-3.5" />
        <History v-else class="w-3.5 h-3.5" />
      </a>
    </div>

    <Teleport to="body">
      <!-- Touch Mailbox Row Action Menu -->
      <div v-if="rowMenu" class="fixed inset-0 z-[65]" @click="closeRowMenu" @contextmenu.prevent="closeRowMenu">
        <div
          class="ed-folio-modal fixed w-[160px] p-1 text-[12px] shadow-xl"
          :style="{ left: rowMenu.x + 'px', top: rowMenu.y + 'px' }"
          @click.stop
        >
          <button type="button" @click="runRowAction((m) => store.copyAddress(m.address))" class="w-full h-8 px-2.5 flex items-center gap-2 text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]">
            <Copy class="w-3.5 h-3.5 text-[var(--ink-muted)]" /><span>复制地址</span>
          </button>
          <button v-if="rowMenu.mb.is_temp" type="button" @click="runRowAction(handleRenew)" class="w-full h-8 px-2.5 flex items-center gap-2 text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]">
            <CalendarPlus class="w-3.5 h-3.5 text-[var(--ink-muted)]" /><span>续期</span>
          </button>
          <button v-if="rowMenu.mb.is_external" type="button" @click="runRowAction(handleSyncExternal)" class="w-full h-8 px-2.5 flex items-center gap-2 text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]">
            <RefreshCw class="w-3.5 h-3.5 text-[var(--ink-muted)]" /><span>立即同步</span>
          </button>
          <button v-if="rowMenu.mb.is_external" type="button" @click="runRowAction((m) => store.openExternalModal(m))" class="w-full h-8 px-2.5 flex items-center gap-2 text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]">
            <KeyRound class="w-3.5 h-3.5 text-[var(--ink-muted)]" /><span>连接凭据</span>
          </button>
          <button type="button" @click="runRowAction(openMailboxSettings)" class="w-full h-8 px-2.5 flex items-center gap-2 text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]">
            <SlidersHorizontal class="w-3.5 h-3.5 text-[var(--ink-muted)]" /><span>所属分组</span>
          </button>
          <template v-if="!rowMenu.mb.is_default && store.canDeleteMailbox(rowMenu.mb)">
            <div class="my-1 border-t border-[var(--rule-faint)]" />
            <button type="button" @click="runRowAction(handleDeleteMailbox)" class="w-full h-8 px-2.5 flex items-center gap-2 text-[var(--accent-vermilion)] hover:bg-[var(--bg-hover)]">
              <Trash2 class="w-3.5 h-3.5" /><span>删除邮箱</span>
            </button>
          </template>
        </div>
      </div>

      <!-- MICRO MODAL 1: Create Group -->
      <Transition name="folio-fade">
        <div
          v-if="showNewLabelModal"
          class="fixed inset-0 ed-backdrop z-[60] flex items-center justify-center p-4"
          @click.self="showNewLabelModal = false"
        >
          <div class="ed-folio-modal w-full max-w-xs p-5 space-y-4">
            <div class="flex items-start justify-between border-b border-[var(--rule-faint)] pb-2.5">
              <div>
                <h3 class="font-serif text-[16px] font-medium text-[var(--ink-primary)]">新建分组</h3>
              </div>
              <button @click="showNewLabelModal = false" class="text-[var(--ink-muted)] hover:text-[var(--ink-primary)]">
                <X class="w-4 h-4" />
              </button>
            </div>

            <input
              v-model="newLabelName"
              @keydown.enter.prevent="submitCreateLabel"
              type="text"
              placeholder="输入分组名称..."
              autofocus
              class="w-full bg-[var(--bg-input)] border border-[var(--rule-medium)] focus:border-[var(--rule-strong)] rounded-[2px] px-3 py-2 text-[12.5px] text-[var(--ink-primary)] placeholder-[var(--ink-faint)] focus:outline-none transition"
            />

            <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--rule-faint)]">
              <button
                @click="showNewLabelModal = false"
                class="ed-btn-outline px-3 py-1.5 text-[12px]"
              >
                取消
              </button>
              <button
                @click="submitCreateLabel"
                :disabled="!newLabelName.trim()"
                class="ed-btn-ink px-4 py-1.5 text-[12px] font-medium disabled:opacity-40"
              >
                创建
              </button>
            </div>
          </div>
        </div>
      </Transition>

      <!-- MICRO MODAL 2: Create Local Mailbox -->
      <Transition name="folio-fade">
        <div
          v-if="newMailboxDomain"
          class="fixed inset-0 ed-backdrop z-[60] flex items-center justify-center p-4"
          @click.self="newMailboxDomain = null"
        >
          <div class="ed-folio-modal w-full max-w-sm p-5 space-y-4">
            <div class="flex items-start justify-between border-b border-[var(--rule-faint)] pb-2.5">
              <div>
                <h3 class="font-serif text-[16px] font-medium text-[var(--ink-primary)]">创建新邮箱</h3>
              </div>
              <button @click="newMailboxDomain = null" class="text-[var(--ink-muted)] hover:text-[var(--ink-primary)]">
                <X class="w-4 h-4" />
              </button>
            </div>

            <div class="space-y-2.5">
              <div class="flex items-center bg-[var(--bg-input)] border border-[var(--rule-medium)] focus-within:border-[var(--rule-strong)] rounded-[2px] overflow-hidden transition">
                <input
                  v-model="newMailboxPrefix"
                  @keydown.enter.prevent="submitAddMailbox"
                  type="text"
                  placeholder="前缀 (如 hello)"
                  autofocus
                  class="flex-1 min-w-0 bg-transparent px-3 py-2 text-[12.5px] font-mono text-[var(--ink-primary)] placeholder-[var(--ink-faint)] focus:outline-none"
                />
                <span class="px-3 py-2 text-[12px] font-mono text-[var(--ink-secondary)] border-l border-[var(--rule-faint)] bg-[var(--bg-subtle)]">
                  @{{ newMailboxDomain.name }}
                </span>
              </div>

              <input
                v-model="newMailboxNote"
                @keydown.enter.prevent="submitAddMailbox"
                type="text"
                placeholder="备注名称（选填）"
                class="w-full bg-[var(--bg-input)] border border-[var(--rule-medium)] focus:border-[var(--rule-strong)] rounded-[2px] px-3 py-2 text-[12.5px] text-[var(--ink-primary)] placeholder-[var(--ink-faint)] focus:outline-none transition"
              />
            </div>

            <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--rule-faint)]">
              <button
                @click="newMailboxDomain = null"
                class="ed-btn-outline px-3 py-1.5 text-[12px]"
              >
                取消
              </button>
              <button
                @click="submitAddMailbox"
                :disabled="!newMailboxPrefix.trim()"
                class="ed-btn-ink px-4 py-1.5 text-[12px] font-medium disabled:opacity-40"
              >
                创建
              </button>
            </div>
          </div>
        </div>
      </Transition>

      <!-- MICRO MODAL 3: Drag & Drop Move vs Co-exist -->
      <Transition name="folio-fade">
        <div
          v-if="pendingDropAction"
          class="fixed inset-0 ed-backdrop z-[60] flex items-center justify-center p-4"
          @click.self="pendingDropAction = null"
        >
          <div class="ed-folio-modal w-full max-w-xs p-5 space-y-4">
            <div class="flex items-start justify-between border-b border-[var(--rule-faint)] pb-2.5">
              <div>
                <h3 class="font-serif text-[16px] font-medium text-[var(--ink-primary)]">调整邮箱分组</h3>
              </div>
              <button @click="pendingDropAction = null" class="text-[var(--ink-muted)] hover:text-[var(--ink-primary)]">
                <X class="w-4 h-4" />
              </button>
            </div>

            <p class="text-[12.5px] text-[var(--ink-secondary)] leading-relaxed">
              将邮箱 <span class="font-mono text-[var(--ink-primary)] font-medium">{{ pendingDropAction.mailbox.address }}</span>
              归入分组 <span class="text-[var(--ink-primary)] font-semibold">「{{ pendingDropAction.targetGroup.name }}」</span>：
            </p>

            <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--rule-faint)]">
              <button
                @click="pendingDropAction = null"
                class="px-2.5 py-1.5 text-[12px] text-[var(--ink-muted)] hover:text-[var(--ink-primary)] transition"
              >
                取消
              </button>
              <button
                @click="executeDropAction('move')"
                :class="[
                  pendingDropAction.targetGroup.label_id === 0 ? 'ed-btn-ink px-3.5' : 'ed-btn-outline px-3',
                  'py-1.5 text-[12px] font-medium'
                ]"
              >
                移动至此组
              </button>
              <button
                v-if="pendingDropAction.targetGroup.label_id !== 0"
                @click="executeDropAction('copy')"
                class="ed-btn-ink px-3.5 py-1.5 text-[12px] font-medium"
              >
                多组共存
              </button>
            </div>
          </div>
        </div>
      </Transition>

      <!-- MICRO MODAL 4: Mailbox Group Settings -->
      <Transition name="folio-fade">
        <div
          v-if="editingMailbox"
          class="fixed inset-0 ed-backdrop z-[60] flex items-center justify-center p-4"
          @click.self="editingMailbox = null"
        >
          <div class="ed-folio-modal w-full max-w-sm p-5 space-y-4">
            <div class="flex items-start justify-between border-b border-[var(--rule-faint)] pb-2.5">
              <div class="min-w-0 pr-2">
                <span class="ed-rubric block">邮箱分组设置</span>
                <p class="font-mono text-[13px] font-semibold text-[var(--ink-primary)] truncate mt-0.5">
                  {{ editingMailbox.address }}
                </p>
              </div>
              <button @click="editingMailbox = null" class="text-[var(--ink-muted)] hover:text-[var(--ink-primary)] flex-shrink-0">
                <X class="w-4 h-4" />
              </button>
            </div>

            <div>
              <div class="flex items-center justify-between mb-2">
                <span class="ed-rubric">所属分组</span>
                <button
                  @click="openNewLabelModal(true)"
                  class="text-[11px] font-mono text-[var(--accent-vermilion)] hover:underline flex items-center gap-0.5"
                >
                  <Plus class="w-3 h-3" />
                  <span>新建分组</span>
                </button>
              </div>

              <div class="flex flex-wrap gap-1.5">
                <button
                  v-for="lbl in availableLabels"
                  :key="lbl.id"
                  type="button"
                  @click="toggleEditLabel(lbl.id)"
                  :class="[
                    'px-2.5 py-1 rounded-[2px] text-[12px] flex items-center gap-1.5 transition border',
                    editForm.label_ids.includes(lbl.id)
                      ? 'bg-[var(--bg-active)] border-[var(--rule-strong)] text-[var(--ink-primary)] font-medium'
                      : 'bg-[var(--bg-input)] border-[var(--rule-faint)] text-[var(--ink-secondary)] hover:border-[var(--rule-medium)]'
                  ]"
                >
                  <span>{{ lbl.name }}</span>
                  <Check v-if="editForm.label_ids.includes(lbl.id)" class="w-3 h-3 text-[var(--accent-vermilion)]" />
                </button>
              </div>
            </div>

            <div class="flex items-center justify-end gap-2 pt-2 border-t border-[var(--rule-faint)]">
              <button
                @click="editingMailbox = null"
                class="ed-btn-outline px-3 py-1.5 text-[12px]"
              >
                取消
              </button>
              <button
                @click="saveMailboxSettings"
                class="ed-btn-ink px-4 py-1.5 text-[12px] font-medium"
              >
                保存
              </button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>
  </aside>
</template>
