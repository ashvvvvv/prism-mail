<script setup>
import { computed, ref, watch, nextTick } from 'vue'
import { useMailStore } from '../stores/mail'
import { X, Send } from 'lucide-vue-next'

const store = useMailStore()

const selectedMailboxId = ref(null)
const recipient = ref('')
const subject = ref('')
const bodyText = ref('')
const draftMailId = ref(null)
const isSending = ref(false)
const recipientInputRef = ref(null)
const bodyInputRef = ref(null)
const canSubmit = computed(() =>
  store.canSend && !isSending.value && !store.confirmState &&
  recipient.value.trim() && subject.value.trim() &&
  store.allMailboxes.some(m => m.id === selectedMailboxId.value)
)
const fields = () => [selectedMailboxId.value, recipient.value, subject.value, bodyText.value]
let initialFields = []

watch(
  () => store.isComposeOpen,
  async (isOpen) => {
    if (isOpen) {
      const preset = store.composePreset
      let presetMailboxId = preset?.mailboxId || null
      if (!presetMailboxId && preset?.fromAddress) {
        const targetAddr = String(preset.fromAddress).trim().toLowerCase()
        const matched = store.allMailboxes.find(
          m => String(m.address || '').toLowerCase() === targetAddr
        )
        if (matched) presetMailboxId = matched.id
      }
      selectedMailboxId.value =
        presetMailboxId ||
        store.selectedMailboxId ||
        store.allMailboxes[0]?.id ||
        null
      recipient.value = preset?.recipient || ''
      subject.value = preset?.subject || ''
      bodyText.value = preset?.body || ''
      draftMailId.value = preset?.draftMailId || null
      initialFields = fields()
      await nextTick()
      if (preset?.recipient) {
        bodyInputRef.value?.focus()
      } else {
        recipientInputRef.value?.focus()
      }
    } else {
      initialFields = []
      recipient.value = ''
      subject.value = ''
      bodyText.value = ''
      draftMailId.value = null
      store.composePreset = null
    }
  }
)

const closeCompose = async () => {
  if (isSending.value || store.confirmState) return
  if (fields().some((value, i) => value !== initialFields[i])) {
    const discard = await store.askConfirm({
      title: '放弃本次编辑？',
      message: '离开后，本次修改不会保存。',
      confirmText: '放弃编辑',
      danger: true
    })
    if (!discard) return
  }
  store.isComposeOpen = false
}

defineExpose({ closeCompose })

const formatSenderOption = (mb) => {
  const hasNote = mb.name && mb.name !== mb.prefix && mb.name !== mb.address
  return hasNote ? `${mb.address} · ${mb.name}` : mb.address
}

const escapeHtml = (str) =>
  String(str || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;')

const handleSend = async () => {
  if (!canSubmit.value || !recipientInputRef.value?.reportValidity()) return
  isSending.value = true
  const activeDraftId = draftMailId.value
  try {
    await store.sendMail({
      mailbox_id: selectedMailboxId.value,
      recipient: recipient.value.trim(),
      subject: subject.value.trim(),
      body_html: `<div>${escapeHtml(bodyText.value).replace(/\n/g, '<br/>')}</div>`,
      body_text: bodyText.value
    })
    if (activeDraftId) {
      try {
        const res = await fetch(`/api/mails/${activeDraftId}?permanent=true`, { method: 'DELETE' })
        if (res.ok) {
          if (store.selectedMail?.id === activeDraftId) {
            store.closeMail()
          }
          await Promise.all([store.fetchMails(), store.fetchCounts()])
        }
      } catch {}
    }
    store.isComposeOpen = false
  } catch (e) {
    store.notify(`发送失败: ${e.message}`, 'error')
  } finally {
    isSending.value = false
  }
}
</script>

<template>
  <Transition name="fade-scale">
    <div
      v-if="store.isComposeOpen"
      class="fixed inset-0 pm-backdrop z-50 flex items-center justify-center sm:p-4"
      :inert="store.confirmState ? true : undefined"
      @click.self="closeCompose" @keydown.esc.prevent="closeCompose"
    >
      <section role="dialog" aria-modal="true" aria-labelledby="compose-title" class="pm-modal composer">
        <header>
          <button type="button" class="close" :disabled="isSending" aria-label="关闭写信" @click="closeCompose">
            <X :size="22" />
          </button>
          <h2 id="compose-title">{{ draftMailId ? '编辑草稿' : '写邮件' }}</h2>
          <button type="button" class="pm-btn-primary send" :disabled="!canSubmit" @click="handleSend">
            <Send :size="17" />{{ isSending ? '发送中…' : '发送' }}
          </button>
        </header>

        <div class="compose-body">
          <label>
            <span>发件人</span>
            <select v-model="selectedMailboxId" :disabled="isSending">
              <option v-if="!store.allMailboxes.length" disabled :value="null">暂无可用邮箱</option>
              <option v-for="mb in store.allMailboxes" :key="mb.id" :value="mb.id">
                {{ formatSenderOption(mb) }}
              </option>
            </select>
          </label>
          <label>
            <span>收件人</span>
            <input
              ref="recipientInputRef" v-model="recipient" :disabled="isSending"
              type="email" inputmode="email" autocapitalize="none" autocomplete="off"
              spellcheck="false" required placeholder="name@example.com"
            >
          </label>
          <label>
            <span>主题</span>
            <input v-model="subject" :disabled="isSending" required placeholder="邮件主题">
          </label>
          <textarea
            ref="bodyInputRef" v-model="bodyText" :disabled="isSending" aria-label="邮件正文"
            @keydown.ctrl.enter.prevent="handleSend" @keydown.meta.enter.prevent="handleSend"
            placeholder="写下邮件内容…" rows="7"
          />
        </div>
      </section>
    </div>
  </Transition>
</template>

<style scoped>
.composer {
  width: min(100%, 600px); height: min(90dvh, 680px); display: flex; flex-direction: column;
  background: var(--bg-reader); border-radius: 18px; overflow: hidden; color: var(--text-primary);
}
header, button, label { display: flex; align-items: center; }
header { flex: none; border-bottom: 1px solid var(--border-hairline); padding: 8px 16px 8px 6px; gap: 6px; }
h2 { font-size: 18px; font-weight: 650; flex: 1; }
button { min-height: 46px; justify-content: center; }
.close { width: 46px; }
.send { padding: 0 17px; border-radius: 14px; font-size: 15px; gap: 8px; }
.send:disabled { opacity: .45; }
.compose-body {
  flex: 1; overflow-y: auto; padding: 0 20px env(safe-area-inset-bottom, 0px);
  display: flex; flex-direction: column; overscroll-behavior: contain;
}
label { flex: none; gap: 16px; min-height: 56px; border-bottom: 1px solid var(--border-hairline); }
label span { width: 3.2em; color: var(--text-secondary); font-size: 14px; }
input, select, textarea {
  flex: 1; width: 100%; min-width: 0; min-height: 46px; outline: none;
  font: inherit; font-size: 16px; background: transparent;
}
label:focus-within { border-color: var(--accent-blue); }
option { background: var(--bg-sheet); color: var(--text-primary); }
textarea { line-height: 1.7; resize: none; min-height: 144px; padding: 18px 0; }
html[data-edition="editorial"] .send { border-radius: 4px; }
@media (max-width: 639px), (max-height: 480px) {
  .composer.pm-modal { width: 100%; height: 100%; border-radius: 0; border: 0; }
}
@media (max-height: 480px) {
  header { padding-top: 2px; padding-bottom: 2px; }
  label { min-height: 48px; }
}
</style>
