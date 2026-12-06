<script setup>
import { ref, computed, watch } from 'vue'
import { useMailStore } from '../stores/mail'
import { X, Check, ChevronDown, Loader2, ExternalLink, Info, AlertTriangle, Eye, EyeOff } from 'lucide-vue-next'

const store = useMailStore()

const PROVIDERS = [
  {
    id: 'gmail',
    name: 'Gmail',
    domains: ['gmail.com', 'googlemail.com'],
    imap_host: 'imap.gmail.com',
    imap_port: 993,
    smtp_host: 'smtp.gmail.com',
    smtp_port: 465,
    placeholder: 'editor@gmail.com',
    passwordPlaceholder: '输入 16 位 Google 应用专用密码',
    guideTitle: 'Gmail 应用专用密码指引',
    guideUrl: 'https://myaccount.google.com/apppasswords',
    guideLinkText: '前往生成',
    guideSteps: [
      [
        { text: '请先在 Google 账户开启 ' },
        { text: '两步验证', strong: true },
        { text: '（个人版 Gmail 已默认启用 IMAP，无需手动查找开关）。' }
      ],
      [
        { text: '点右上角「前往生成」创建 ' },
        { text: '16 位应用专用密码', strong: true },
        { text: ' 并粘贴至上方密码框。' }
      ]
    ],
    guideNote: '请勿填写 Google 登录密码；若为 Workspace 企业邮箱，可能受管理员 OAuth 策略限制。'
  },
  {
    id: 'qq',
    name: 'QQ 邮箱',
    domains: ['qq.com', 'foxmail.com', 'vip.qq.com'],
    imap_host: 'imap.qq.com',
    imap_port: 993,
    smtp_host: 'smtp.qq.com',
    smtp_port: 465,
    placeholder: '10001@qq.com',
    passwordPlaceholder: '输入 16 位 QQ 邮箱授权码',
    guideTitle: 'QQ 邮箱授权码指引',
    guideUrl: 'https://mail.qq.com',
    guideLinkText: '打开网页版',
    guideSteps: [
      [
        { text: '使用 ' },
        { text: '电脑浏览器', strong: true },
        { text: ' 登录 mail.qq.com → 右上角 ' },
        { text: '设置 → 账号与安全', strong: true },
        { text: '（旧版为「账户」）。' }
      ],
      [
        { text: '下滑找到 ' },
        { text: 'POP3/IMAP/SMTP 服务', strong: true },
        { text: '，开启 IMAP/SMTP 并验证手机，复制 ' },
        { text: '16 位授权码', strong: true },
        { text: '。' }
      ]
    ],
    guideNote: '手机 QQ / 邮箱 App 无此入口；未绑定手机号时该选项会隐藏；请勿填写 QQ 登录密码。'
  },
  {
    id: '163',
    name: '网易 163',
    domains: ['163.com', '126.com', 'yeah.net'],
    imap_host: 'imap.163.com',
    imap_port: 993,
    smtp_host: 'smtp.163.com',
    smtp_port: 465,
    placeholder: 'name@163.com',
    passwordPlaceholder: '输入 16 位客户端授权密码',
    guideTitle: '网易邮箱授权密码指引',
    guideUrl: 'https://mail.163.com',
    guideLinkText: '打开网页版',
    guideSteps: [
      [
        { text: '使用 ' },
        { text: '电脑浏览器', strong: true },
        { text: ' 登录网易邮箱网页版 → 顶部 ' },
        { text: '设置 → POP3/SMTP/IMAP', strong: true },
        { text: '。' }
      ],
      [
        { text: '开启 ' },
        { text: 'IMAP/SMTP 服务', strong: true },
        { text: ' 并完成短信验证，复制弹出的 ' },
        { text: '16 位客户端授权密码', strong: true },
        { text: '。' }
      ]
    ],
    guideNote: '授权密码仅完整显示一次，遗忘可在同页「新增授权密码」；输入 126 / yeah 邮箱会自动切换配置。'
  },
  {
    id: 'outlook',
    name: 'Outlook',
    domains: ['outlook.com', 'hotmail.com', 'live.com', 'msn.com'],
    imap_host: 'outlook.office365.com',
    imap_port: 993,
    smtp_host: 'smtp.office365.com',
    smtp_port: 587,
    placeholder: 'desk@outlook.com',
    passwordPlaceholder: '仅适用于仍支持传统 IMAP 的企业 / 自托管账户',
    guideTitle: '微软已停用个人版密码直连',
    guideTone: 'warn',
    guideUrl: 'https://outlook.live.com/mail/0/options/mail/forwarding',
    guideLinkText: '转发设置',
    guideSteps: [
      [
        { text: '微软自 2024 年 9 月起已对 ' },
        { text: '个人版 Outlook / Hotmail', strong: true },
        { text: ' 停用密码与应用密码直连 IMAP（强制 OAuth2）。' }
      ],
      [
        { text: '个人账号建议点右上角配置 ' },
        { text: '自动转发', strong: true },
        { text: ' 至你的 PrismMail 域名邮箱收信。' }
      ]
    ],
    guideNote: '若使用仍保留传统 IMAP 的企业 / 自托管 Exchange，可展开下方服务器参数调整主机与端口。'
  },
  {
    id: 'icloud',
    name: 'iCloud',
    domains: ['icloud.com', 'me.com', 'mac.com'],
    imap_host: 'imap.mail.me.com',
    imap_port: 993,
    smtp_host: 'smtp.mail.me.com',
    smtp_port: 587,
    placeholder: 'reader@icloud.com',
    passwordPlaceholder: '输入 App 专用密码 (xxxx-xxxx-xxxx-xxxx)',
    guideTitle: 'iCloud App 专用密码指引',
    guideUrl: 'https://account.apple.com',
    guideLinkText: 'Apple 账户',
    guideSteps: [
      [
        { text: '确保 Apple 账户已开启 ' },
        { text: '双重认证', strong: true },
        { text: '，登录 account.apple.com → ' },
        { text: '登录与安全 → App 专用密码', strong: true },
        { text: '。' }
      ],
      [
        { text: '点击生成并完整复制 ' },
        { text: '16 位专用密码', strong: true },
        { text: '（连同中间短横线一起粘贴）。' }
      ]
    ],
    guideNote: '请勿填写 Apple 账户主密码；收信主机为 imap.mail.me.com，发信为 smtp.mail.me.com:587。'
  },
  {
    id: 'custom',
    name: '自定义 IMAP',
    domains: [],
    imap_host: '',
    imap_port: 993,
    smtp_host: '',
    smtp_port: 465,
    placeholder: 'name@press-agency.com',
    passwordPlaceholder: '输入邮箱客户端授权码或密码',
    guideTitle: '自定义邮局配置指引',
    guideUrl: '',
    guideLinkText: '',
    guideSteps: [
      [
        { text: '展开下方 ' },
        { text: '服务器参数', strong: true },
        { text: '，填写服务商提供的 IMAP / SMTP 主机名与端口。' }
      ],
      [
        { text: '密码框填写对应的 ' },
        { text: '客户端授权密码', strong: true },
        { text: '（腾讯企邮、阿里企邮、飞书邮箱及自建邮局均支持）。' }
      ]
    ],
    guideNote: '常见加密端口：IMAP SSL 为 993，SMTP SSL 为 465，SMTP STARTTLS 为 587。'
  }
]

const selectedProvider = ref('gmail')
const address = ref('')
const authPassword = ref('')
const showPassword = ref(false)
const remarkName = ref('')
const imapHost = ref('imap.gmail.com')
const imapPort = ref(993)
const smtpHost = ref('smtp.gmail.com')
const smtpPort = ref(465)
const selectedLabelIds = ref([])
const syncHistory = ref(false)
const showAdvanced = ref(false)

const isTesting = ref(false)
const isSaving = ref(false)
const statusMsg = ref(null)

const currentProviderCfg = computed(() => {
  return PROVIDERS.find(p => p.id === selectedProvider.value) || PROVIDERS[0]
})

const guideLink = computed(() => {
  const cfg = currentProviderCfg.value
  if (!cfg.guideUrl) return null
  if (cfg.id === '163') {
    const dom = address.value.trim().toLowerCase().split('@')[1] || ''
    if (dom === '126.com') return { url: 'https://mail.126.com', text: '打开 126 邮箱' }
    if (dom === 'yeah.net') return { url: 'https://mail.yeah.net', text: '打开 Yeah 邮箱' }
  }
  return { url: cfg.guideUrl, text: cfg.guideLinkText || '前往查看' }
})

const availableLabels = computed(() => {
  return store.mailboxLabels || []
})

const selectProvider = (provId) => {
  selectedProvider.value = provId
  const cfg = PROVIDERS.find(p => p.id === provId)
  if (cfg) {
    imapHost.value = cfg.imap_host
    imapPort.value = cfg.imap_port
    smtpHost.value = cfg.smtp_host
    smtpPort.value = cfg.smtp_port
    showAdvanced.value = provId === 'custom'
  }
  statusMsg.value = null
}

const handleAddressInput = () => {
  statusMsg.value = null
  const val = address.value.trim().toLowerCase()
  if (!val.includes('@')) return
  const dom = val.split('@')[1]
  if (!dom) return

  if (dom === '126.com') {
    selectedProvider.value = '163'
    imapHost.value = 'imap.126.com'
    imapPort.value = 993
    smtpHost.value = 'smtp.126.com'
    smtpPort.value = 465
    return
  }
  if (dom === 'yeah.net') {
    selectedProvider.value = '163'
    imapHost.value = 'imap.yeah.net'
    imapPort.value = 993
    smtpHost.value = 'smtp.yeah.net'
    smtpPort.value = 465
    return
  }

  for (const p of PROVIDERS) {
    if (p.domains.includes(dom)) {
      selectedProvider.value = p.id
      imapHost.value = p.imap_host
      imapPort.value = p.imap_port
      smtpHost.value = p.smtp_host
      smtpPort.value = p.smtp_port
      return
    }
  }
}

const toggleLabel = (id) => {
  const idx = selectedLabelIds.value.indexOf(id)
  if (idx > -1) {
    selectedLabelIds.value.splice(idx, 1)
  } else {
    selectedLabelIds.value.push(id)
  }
}

watch(
  () => store.isExternalModalOpen,
  (isOpen) => {
    if (isOpen) {
      statusMsg.value = null
      showPassword.value = false
      const editing = store.editingExternalMailbox
      if (editing) {
        selectedProvider.value = editing.provider && editing.provider !== 'local' ? editing.provider : 'custom'
        address.value = editing.address || ''
        authPassword.value = ''
        remarkName.value = editing.name && editing.name !== editing.prefix ? editing.name : ''
        imapHost.value = editing.imap_host || ''
        imapPort.value = editing.imap_port || 993
        smtpHost.value = editing.smtp_host || ''
        smtpPort.value = editing.smtp_port || 465
        selectedLabelIds.value = [...(editing.label_ids || (editing.labels ? editing.labels.map(l => l.id) : []))]
        syncHistory.value = Boolean(editing.sync_history)
        showAdvanced.value = selectedProvider.value === 'custom'
      } else {
        selectProvider('gmail')
        address.value = ''
        authPassword.value = ''
        remarkName.value = ''
        const defaultLbl = availableLabels.value.find(l => l.name === '常用邮箱' || l.name === '核心日常与管理') || availableLabels.value[0]
        selectedLabelIds.value = defaultLbl ? [defaultLbl.id] : []
        syncHistory.value = false
        showAdvanced.value = false
      }
    } else {
      store.editingExternalMailbox = null
    }
  }
)

const closeModal = () => {
  store.isExternalModalOpen = false
}

const buildPayload = () => ({
  address: address.value.trim(),
  auth_password: authPassword.value.trim(),
  name: remarkName.value.trim(),
  provider: selectedProvider.value,
  imap_host: imapHost.value.trim(),
  imap_port: Number(imapPort.value) || 993,
  smtp_host: smtpHost.value.trim(),
  smtp_port: Number(smtpPort.value) || 465,
  label_ids: selectedLabelIds.value,
  sync_history: syncHistory.value,
  test_smtp: true
})

const isEditingExisting = computed(() => Boolean(store.editingExternalMailbox))

const effectivePasswordPlaceholder = computed(() => {
  if (isEditingExisting.value) {
    return '留空则沿用已保存的授权码（改开关或备注无需重填）'
  }
  return currentProviderCfg.value.passwordPlaceholder
})

const handleTestConnection = async () => {
  if (!address.value.trim() || (!authPassword.value.trim() && !isEditingExisting.value)) {
    statusMsg.value = { type: 'error', text: '请填写完整的外部邮箱地址与授权密码' }
    return
  }
  isTesting.value = true
  statusMsg.value = null
  try {
    const res = await store.testExternalMailbox(buildPayload())
    statusMsg.value = { type: 'success', text: res.message }
  } catch (err) {
    statusMsg.value = { type: 'error', text: err.message || '服务器握手验证失败' }
  } finally {
    isTesting.value = false
  }
}

const handleSaveAndSync = async () => {
  if (!address.value.trim() || (!authPassword.value.trim() && !isEditingExisting.value)) {
    statusMsg.value = { type: 'error', text: '请填写完整的外部邮箱地址与授权密码' }
    return
  }
  isSaving.value = true
  statusMsg.value = null
  try {
    await store.saveExternalMailbox(buildPayload())
    closeModal()
  } catch (err) {
    statusMsg.value = { type: 'error', text: err.message || '外部信箱接入失败' }
  } finally {
    isSaving.value = false
  }
}
</script>

<template>
  <Transition name="folio-fade">
    <div
      v-if="store.isExternalModalOpen"
      class="fixed inset-0 ed-backdrop z-50 flex items-end sm:items-center justify-center p-0 sm:p-4"
      @click.self="closeModal"
    >
      <div class="ed-folio-modal w-full max-w-lg max-h-[90dvh] flex flex-col overflow-hidden">
        <!-- Header -->
        <div class="px-4 sm:px-5 py-3.5 border-b border-[var(--rule-medium)] bg-[var(--bg-linen)] flex items-center justify-between flex-shrink-0">
          <h3 class="font-serif text-[17px] font-medium text-[var(--ink-primary)]">
            {{ store.editingExternalMailbox ? '更新外部邮箱凭据' : '添加外部邮箱' }}
          </h3>
          <button @click="closeModal" class="p-1 -mr-1 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] transition">
            <X class="w-4 h-4" />
          </button>
        </div>

        <div class="p-4 sm:p-5 space-y-4 overflow-y-auto">
          <!-- Provider Segmented Matrix -->
          <div class="grid grid-cols-3 sm:grid-cols-6 border border-[var(--rule-medium)] rounded-[2px] bg-[var(--bg-subtle)] p-1 gap-1">
            <button
              v-for="p in PROVIDERS"
              :key="p.id"
              type="button"
              @click="selectProvider(p.id)"
              :class="[
                'py-1.5 px-1 text-[11px] transition text-center truncate rounded-[1px]',
                selectedProvider === p.id
                  ? 'bg-[var(--ink-primary)] text-[var(--bg-salon)] font-medium'
                  : 'text-[var(--ink-muted)] hover:text-[var(--ink-primary)] hover:bg-[var(--bg-hover)]'
              ]"
            >
              {{ p.name }}
            </button>
          </div>

          <!-- Credentials Inputs -->
          <div class="space-y-3">
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <input
                v-model="address"
                @input="handleAddressInput"
                type="email"
                :placeholder="currentProviderCfg.placeholder"
                class="sm:col-span-2 bg-[var(--bg-input)] border border-[var(--rule-medium)] focus:border-[var(--rule-strong)] rounded-[2px] px-3 py-2 text-[12.5px] font-mono text-[var(--ink-primary)] placeholder-[var(--ink-faint)] focus:outline-none transition"
              />
              <input
                v-model="remarkName"
                type="text"
                placeholder="备注名称 (选填)"
                class="bg-[var(--bg-input)] border border-[var(--rule-medium)] focus:border-[var(--rule-strong)] rounded-[2px] px-3 py-2 text-[12.5px] text-[var(--ink-primary)] placeholder-[var(--ink-faint)] focus:outline-none transition"
              />
            </div>

            <div class="space-y-2.5">
              <div class="relative">
                <input
                  v-model="authPassword"
                  :type="showPassword ? 'text' : 'password'"
                  :placeholder="effectivePasswordPlaceholder"
                  class="w-full bg-[var(--bg-input)] border border-[var(--rule-medium)] focus:border-[var(--rule-strong)] rounded-[2px] pl-3 pr-9 py-2 text-[12.5px] font-mono text-[var(--ink-primary)] placeholder-[var(--ink-faint)] focus:outline-none transition"
                />
                <button
                  type="button"
                  @click="showPassword = !showPassword"
                  :title="showPassword ? '隐藏授权码' : '显示授权码'"
                  class="absolute right-2.5 top-1/2 -translate-y-1/2 p-1 text-[var(--ink-muted)] hover:text-[var(--ink-primary)] transition"
                >
                  <EyeOff v-if="showPassword" class="w-3.5 h-3.5" />
                  <Eye v-else class="w-3.5 h-3.5" />
                </button>
              </div>

              <!-- Structured Readability Guide Card -->
              <div
                :class="[
                  'rounded-[2px] border px-3.5 py-3 space-y-2',
                  currentProviderCfg.guideTone === 'warn'
                    ? 'bg-[var(--accent-vermilion-soft)] border-[var(--accent-vermilion-border)]'
                    : 'bg-[var(--bg-ledger)] border-[var(--rule-faint)]'
                ]"
              >
                <div class="flex items-center justify-between gap-2 pb-1.5 border-b border-[var(--rule-faint)]">
                  <div class="flex items-center gap-1.5 min-w-0">
                    <AlertTriangle
                      v-if="currentProviderCfg.guideTone === 'warn'"
                      class="w-3.5 h-3.5 flex-shrink-0 text-[var(--accent-vermilion)]"
                    />
                    <Info
                      v-else
                      class="w-3.5 h-3.5 flex-shrink-0 text-[var(--ink-muted)]"
                    />
                    <span
                      :class="[
                        'text-[12px] font-medium truncate',
                        currentProviderCfg.guideTone === 'warn'
                          ? 'text-[var(--accent-vermilion)]'
                          : 'text-[var(--ink-primary)]'
                      ]"
                    >
                      {{ currentProviderCfg.guideTitle }}
                    </span>
                  </div>
                  <a
                    v-if="guideLink"
                    :href="guideLink.url"
                    target="_blank"
                    rel="noopener noreferrer"
                    class="inline-flex items-center gap-1 text-[11.5px] font-medium text-[var(--accent-vermilion)] hover:underline underline-offset-2 flex-shrink-0"
                  >
                    <span>{{ guideLink.text }}</span>
                    <ExternalLink class="w-3 h-3" />
                  </a>
                </div>

                <ol class="space-y-1.5 text-[12px] leading-[1.65] text-[var(--ink-secondary)]">
                  <li
                    v-for="(step, sIdx) in currentProviderCfg.guideSteps"
                    :key="sIdx"
                    class="flex items-start gap-2"
                  >
                    <span class="font-mono text-[10.5px] text-[var(--ink-muted)] mt-[2.5px] flex-shrink-0 select-none">
                      0{{ sIdx + 1 }}
                    </span>
                    <span class="min-w-0">
                      <template v-for="(seg, pIdx) in step" :key="pIdx">
                        <strong v-if="seg.strong" class="font-semibold text-[var(--ink-primary)]">{{ seg.text }}</strong>
                        <template v-else>{{ seg.text }}</template>
                      </template>
                    </span>
                  </li>
                </ol>

                <p
                  v-if="currentProviderCfg.guideNote"
                  class="pt-1.5 border-t border-[var(--rule-faint)] text-[11px] leading-[1.55] text-[var(--ink-muted)]"
                >
                  {{ currentProviderCfg.guideNote }}
                </p>
              </div>
            </div>

            <!-- Historical Mail Sync Toggle -->
            <div class="rounded-[2px] border border-[var(--rule-medium)] bg-[var(--bg-ledger)] px-3.5 py-2.5 flex items-center justify-between gap-3">
              <div class="min-w-0 space-y-0.5">
                <div class="flex items-center gap-2">
                  <span class="text-[12.5px] font-medium text-[var(--ink-primary)]">同步历史邮件</span>
                  <span
                    :class="[
                      'px-1.5 py-0.5 text-[10px] font-mono rounded-[2px] border',
                      syncHistory
                        ? 'bg-[var(--accent-vermilion-soft)] border-[var(--accent-vermilion-border)] text-[var(--accent-vermilion)]'
                        : 'bg-[var(--bg-subtle)] border-[var(--rule-faint)] text-[var(--ink-muted)]'
                    ]"
                  >
                    {{ syncHistory ? '拉取旧信' : '仅收新信' }}
                  </span>
                </div>
                <p class="text-[11px] leading-[1.5] text-[var(--ink-muted)]">
                  {{ syncHistory ? '开启后将在后台逐步拉取原收件箱中的历史邮件' : '默认关闭：仅接收接入后的新邮件，不拉取原邮箱历史旧信' }}
                </p>
              </div>
              <button
                type="button"
                role="switch"
                :aria-checked="syncHistory"
                @click="syncHistory = !syncHistory"
                :class="[
                  'relative inline-flex h-5 w-9 flex-shrink-0 items-center rounded-full border transition-colors',
                  syncHistory
                    ? 'bg-[var(--ink-primary)] border-[var(--ink-primary)]'
                    : 'bg-[var(--bg-subtle)] border-[var(--rule-medium)]'
                ]"
              >
                <span
                  :class="[
                    'inline-block h-3.5 w-3.5 transform rounded-full transition-transform',
                    syncHistory
                      ? 'translate-x-[18px] bg-[var(--bg-salon)]'
                      : 'translate-x-[2px] bg-[var(--ink-muted)]'
                  ]"
                />
              </button>
            </div>

            <!-- Group Assignment -->
            <div v-if="availableLabels.length > 0" class="flex flex-wrap gap-1.5 pt-0.5">
              <button
                v-for="lbl in availableLabels"
                :key="lbl.id"
                type="button"
                @click="toggleLabel(lbl.id)"
                :class="[
                  'px-2.5 py-1 rounded-[2px] text-[11.5px] flex items-center gap-1.5 transition border',
                  selectedLabelIds.includes(lbl.id)
                    ? 'bg-[var(--bg-active)] border-[var(--rule-strong)] text-[var(--ink-primary)] font-medium'
                    : 'bg-[var(--bg-input)] border-[var(--rule-faint)] text-[var(--ink-secondary)] hover:border-[var(--rule-medium)]'
                ]"
              >
                <span>{{ lbl.name }}</span>
                <Check v-if="selectedLabelIds.includes(lbl.id)" class="w-3 h-3 text-[var(--accent-vermilion)]" />
              </button>
            </div>

            <!-- Advanced IMAP / SMTP Server Parameters -->
            <div class="rounded-[2px] border border-[var(--rule-medium)] bg-[var(--bg-subtle)] overflow-hidden">
              <button
                type="button"
                @click="showAdvanced = !showAdvanced"
                class="w-full px-3 py-1.5 flex items-center justify-between text-[11px] font-mono text-[var(--ink-muted)] hover:text-[var(--ink-primary)] transition"
              >
                <span class="truncate pr-2">IMAP {{ imapHost || '未配置' }}:{{ imapPort }} · SMTP {{ smtpHost || '未配置' }}:{{ smtpPort }}</span>
                <ChevronDown :class="['w-3.5 h-3.5 flex-shrink-0 transition-transform', { 'rotate-180': showAdvanced }]" />
              </button>

              <div v-if="showAdvanced" class="p-2.5 border-t border-[var(--rule-faint)] grid grid-cols-3 gap-2 bg-[var(--bg-ledger)]">
                <input
                  v-model="imapHost"
                  type="text"
                  placeholder="IMAP 主机 (如 imap.domain.com)"
                  class="col-span-2 bg-[var(--bg-input)] border border-[var(--rule-medium)] rounded-[2px] px-2.5 py-1.5 text-[12px] font-mono text-[var(--ink-primary)] focus:outline-none"
                />
                <input
                  v-model.number="imapPort"
                  type="number"
                  placeholder="993"
                  class="bg-[var(--bg-input)] border border-[var(--rule-medium)] rounded-[2px] px-2.5 py-1.5 text-[12px] font-mono text-[var(--ink-primary)] focus:outline-none"
                />
                <input
                  v-model="smtpHost"
                  type="text"
                  placeholder="SMTP 主机 (如 smtp.domain.com)"
                  class="col-span-2 bg-[var(--bg-input)] border border-[var(--rule-medium)] rounded-[2px] px-2.5 py-1.5 text-[12px] font-mono text-[var(--ink-primary)] focus:outline-none"
                />
                <input
                  v-model.number="smtpPort"
                  type="number"
                  placeholder="465"
                  class="bg-[var(--bg-input)] border border-[var(--rule-medium)] rounded-[2px] px-2.5 py-1.5 text-[12px] font-mono text-[var(--ink-primary)] focus:outline-none"
                />
              </div>
            </div>
          </div>

          <!-- Status Banner -->
          <div
            v-if="statusMsg"
            :class="[
              'px-3 py-2 rounded-[2px] border text-[12px] font-mono',
              statusMsg.type === 'success'
                ? 'bg-[var(--accent-forest-soft)] border-[var(--accent-forest-border)] text-[var(--accent-forest)]'
                : 'bg-[var(--accent-vermilion-soft)] border-[var(--accent-vermilion-border)] text-[var(--accent-vermilion)]'
            ]"
          >
            {{ statusMsg.text }}
          </div>
        </div>

        <!-- Footer -->
        <div class="px-4 sm:px-5 pt-3.5 pb-safe-footer border-t border-[var(--rule-medium)] bg-[var(--bg-linen)] flex items-center justify-between flex-shrink-0">
          <button
            type="button"
            @click="handleTestConnection"
            :disabled="isTesting || isSaving"
            class="ed-btn-outline px-3 py-1.5 text-[12px] disabled:opacity-40 flex items-center gap-1.5"
          >
            <Loader2 v-if="isTesting" class="w-3.5 h-3.5 animate-spin" />
            <span>{{ isTesting ? '验证中...' : '测试连接' }}</span>
          </button>

          <div class="flex items-center gap-2">
            <button
              type="button"
              @click="closeModal"
              class="ed-btn-outline px-3.5 py-1.5 text-[12px]"
            >
              取消
            </button>
            <button
              type="button"
              @click="handleSaveAndSync"
              :disabled="isSaving || isTesting"
              class="ed-btn-ink px-4 py-1.5 text-[12px] font-medium disabled:opacity-40 flex items-center gap-1.5"
            >
              <Loader2 v-if="isSaving" class="w-3.5 h-3.5 animate-spin" />
              <span>{{ isSaving ? '同步中...' : '保存并同步' }}</span>
            </button>
          </div>
        </div>
      </div>
    </div>
  </Transition>
</template>
