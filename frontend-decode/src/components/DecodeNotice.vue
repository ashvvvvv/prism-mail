<script setup>
/** Dismissible sidebar card with a dithered art strip — one useful next step, not an ad. */
import { computed, ref } from 'vue'
import { X } from './pixelIcons'
import { useMailStore } from '../stores/mail'
import DecodeField from './DecodeField.vue'

const store = useMailStore()
const dismissed = ref(new Set(JSON.parse(localStorage.getItem('prism_decode_notice_off') || '[]')))

const notice = computed(() => {
  const caps = store.capabilities || {}
  const list = []
  if (store.canCreateTemp) {
    list.push({
      id: 'temp',
      title: '临时邮箱，用完就走',
      body: '注册网站、收验证码都合适。到期自动清理，不碰你的主邮箱。',
      action: '新建一个',
      run: () => store.openTempModal(),
      seed: 11
    })
  }
  if (caps.can_add_external) {
    list.push({
      id: 'external',
      title: '把 Gmail、QQ 邮箱也收进来',
      body: '填上授权码，就能在这里统一收发，原邮箱照常可用。',
      action: '接入邮箱',
      run: () => store.openExternalModal(),
      seed: 5
    })
  }
  return list.find(n => !dismissed.value.has(n.id)) || null
})

const dismiss = () => {
  if (!notice.value) return
  const next = new Set(dismissed.value)
  next.add(notice.value.id)
  dismissed.value = next
  localStorage.setItem('prism_decode_notice_off', JSON.stringify([...next]))
}

const run = () => {
  store.isMobileNavOpen = false
  notice.value?.run()
}
</script>

<template>
  <Transition name="card-fold">
    <div
      v-if="notice"
      :key="notice.id"
      class="relative rounded-[18px] bg-[var(--bg-sheet)] shadow-[var(--nav-active-shadow)] p-3"
    >
      <DecodeField
        mode="dither"
        :seed="notice.seed"
        :cell="2.5"
        :focus-x="0.74"
        :focus-y="0.5"
        :spread="0.6"
        class="h-[76px] -mx-1 -mt-1"
      />
      <button
        type="button"
        @click="dismiss"
        class="absolute top-2.5 right-2.5 w-5 h-5 rounded-full flex items-center justify-center bg-[var(--text-faint)] text-white hover:bg-[var(--text-muted)] transition"
        aria-label="不再显示"
        title="不再显示"
      >
        <X class="w-3 h-3 stroke-[2.5]" />
      </button>
      <div class="pt-1.5">
        <p class="text-[13px] font-semibold leading-[1.3] tracking-[-0.01em] text-[var(--text-primary)]" style="text-wrap: balance">
          {{ notice.title }}
        </p>
        <p class="mt-1 text-[11.5px] leading-[1.5] text-[var(--text-muted)]">
          {{ notice.body }}
        </p>
        <button
          type="button"
          @click="run"
          class="mt-3 w-full h-8 rounded-[10px] bg-[var(--bg-card)] hover:bg-[var(--bg-active)] text-[12px] font-medium text-[var(--text-primary)] transition"
        >
          {{ notice.action }}
        </button>
      </div>
    </div>
  </Transition>
</template>
