<script setup>
/** Deterministic 5x5 mirrored pixel avatar, so the same sender always looks the same. */
import { computed } from 'vue'

const props = defineProps({
  seed: { type: String, default: '' },
  size: { type: Number, default: 32 },
  dim: { type: Boolean, default: false }
})

// Pastel secondaries from the palette; pixels are drawn in near-black on top.
const PALETTE = ['#a0daf7', '#dfc8f5', '#ffd1d4', '#b3f4a8', '#f4f9a7', '#c9d3ff']

const fnv = (str) => {
  let h = 0x811c9dc5
  for (let i = 0; i < str.length; i++) {
    h ^= str.charCodeAt(i)
    h = Math.imul(h, 0x01000193)
  }
  return h >>> 0
}

const model = computed(() => {
  const key = String(props.seed || '?').trim().toLowerCase()
  const h = fnv(key)
  const h2 = fnv(key + '#')
  const cells = []
  let on = 0
  for (let row = 0; row < 5; row++) {
    for (let col = 0; col < 3; col++) {
      const bit = (h2 >>> (row * 3 + col)) & 1
      if (bit) {
        on++
        cells.push([col, row])
        if (col < 2) cells.push([4 - col, row])
      }
    }
  }
  if (on < 4) {
    cells.push([2, 1], [2, 2], [1, 3], [3, 3])
  }
  return { bg: PALETTE[h % PALETTE.length], cells }
})
</script>

<template>
  <svg
    :width="size"
    :height="size"
    viewBox="0 0 9 9"
    class="flex-shrink-0 rounded-[30%] transition-opacity"
    :class="dim ? 'opacity-70' : ''"
    aria-hidden="true"
    shape-rendering="crispEdges"
  >
    <rect width="9" height="9" :fill="model.bg" />
    <rect
      v-for="([x, y], i) in model.cells"
      :key="i"
      :x="2 + x"
      :y="2 + y"
      width="1"
      height="1"
      fill="var(--avatar-ink)"
    />
  </svg>
</template>
