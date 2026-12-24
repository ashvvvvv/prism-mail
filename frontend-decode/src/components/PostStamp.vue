<script setup>
/**
 * PostStamp — the opened mail's postage: a perforated stamp carrying the
 * sender's pixel portrait and domain, cancelled by a round postmark with the
 * received date and time, plus wavy cancel lines. Purely decorative.
 */
import { computed } from 'vue'
import PixelAvatar from './PixelAvatar.vue'

const props = defineProps({
  seed: { type: String, default: '' },
  label: { type: String, default: '' },
  date: { type: String, default: '' }
})

const PALETTE = ['#a0daf7', '#dfc8f5', '#ffd1d4', '#b3f4a8', '#f4f9a7', '#c9d3ff']
const fnv = (str) => {
  let h = 0x811c9dc5
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return h >>> 0
}
const bg = computed(() => PALETTE[fnv(String(props.seed || '?').trim().toLowerCase()) % PALETTE.length])
const tilt = computed(() => (fnv(props.seed + '~') % 7) - 3) // -3..3 deg, stable per sender

const stamp = computed(() => {
  const d = props.date ? new Date(props.date) : null
  if (!d || Number.isNaN(d.getTime())) return { day: '', time: '' }
  const p = (n) => String(n).padStart(2, '0')
  return { day: `${d.getFullYear()}.${p(d.getMonth() + 1)}.${p(d.getDate())}`, time: `${p(d.getHours())}:${p(d.getMinutes())}` }
})
const ringText = computed(() => `PRISMMAIL ✦ ${stamp.value.day} ✦ DECODED ✦`)
const uid = `pm-ring-${Math.random().toString(36).slice(2, 8)}`
</script>

<template>
  <div class="w-[168px] h-[96px] select-none pointer-events-none" aria-hidden="true">
    <!-- the stamp -->
    <div
      class="dc-stamp absolute left-0 top-0 w-[76px] h-[92px] p-[7px]"
      :style="{ background: bg, transform: `rotate(${tilt}deg)` }"
    >
      <div class="h-full w-full flex flex-col items-center justify-between border border-[rgba(18,18,18,0.18)] pt-1.5 pb-1">
        <PixelAvatar :seed="seed" :size="45" />
        <span class="max-w-full px-1 truncate font-mono text-[8.5px] leading-none text-[rgba(18,18,18,0.72)]">{{ label }}</span>
      </div>
    </div>

    <!-- the postmark, overlapping the stamp's right edge -->
    <svg class="dc-postmark absolute left-[44px] top-[10px] -rotate-[14deg]" width="76" height="76" viewBox="0 0 76 76" fill="none">
      <defs>
        <path :id="uid" d="M38 38 m-28 0 a28 28 0 1 1 56 0 a28 28 0 1 1 -56 0" />
      </defs>
      <circle cx="38" cy="38" r="35" stroke="currentColor" stroke-width="1.6" />
      <circle cx="38" cy="38" r="21" stroke="currentColor" stroke-width="1" />
      <text font-family="Geist Mono, ui-monospace, monospace" font-size="7.2" font-weight="600" fill="currentColor" letter-spacing="0.6">
        <textPath :href="`#${uid}`" textLength="172" lengthAdjust="spacingAndGlyphs">{{ ringText }}</textPath>
      </text>
      <text x="38" y="41.5" text-anchor="middle" font-family="Geist Mono, ui-monospace, monospace" font-size="11" font-weight="700" fill="currentColor">{{ stamp.time }}</text>
    </svg>

    <!-- wavy cancel lines -->
    <svg class="dc-postmark absolute left-[112px] top-[26px] -rotate-[14deg]" width="56" height="40" viewBox="0 0 56 40" fill="none">
      <path v-for="k in 4" :key="k" :d="`M0 ${4 + k * 7} q7 -5 14 0 t14 0 t14 0 t14 0`" stroke="currentColor" stroke-width="1.5" />
    </svg>
  </div>
</template>
