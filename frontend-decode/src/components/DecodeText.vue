<script setup>
/**
 * DecodeText — when the text changes, each character briefly shows a glyph
 * in the accent colour and settles left-to-right (~450ms).
 * Real characters keep their layout box the whole time, so nothing reflows.
 */
import { ref, watch, onBeforeUnmount } from 'vue'

const props = defineProps({
  text: { type: String, default: '' },
  duration: { type: Number, default: 460 }
})

const GLYPHS = '#*{}<>/=+@[]'
const chars = ref([])
const settled = ref(Infinity)
const frame = ref(0)
let raf = 0

const reduced = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

const run = (text) => {
  cancelAnimationFrame(raf)
  chars.value = [...(text || '')]
  if (reduced() || chars.value.length > 140) {
    settled.value = Infinity
    return
  }
  const total = chars.value.length
  const begin = performance.now()
  const step = (now) => {
    const t = now - begin
    const p = Math.min(1, t / props.duration)
    settled.value = Math.floor(p * (total + 4)) - 4
    frame.value = Math.floor(t / 45)
    if (p < 1) raf = requestAnimationFrame(step)
    else settled.value = Infinity
  }
  settled.value = -4
  raf = requestAnimationFrame(step)
}

const glyphAt = (k) => GLYPHS[(k * 7 + frame.value * 13) % GLYPHS.length]

watch(() => props.text, run, { immediate: true })
onBeforeUnmount(() => cancelAnimationFrame(raf))
</script>

<template>
  <span :aria-label="text">
    <template v-if="settled === Infinity">{{ text }}</template>
    <template v-else>
      <span
        v-for="(c, k) in chars"
        :key="k"
        aria-hidden="true"
        class="relative"
      ><span :class="k >= settled && c.trim() ? 'opacity-0' : ''">{{ c }}</span><span
          v-if="k >= settled && k < settled + 6 && c.trim()"
          class="absolute inset-0 flex items-center justify-center font-mono text-[var(--accent)]"
        >{{ glyphAt(k) }}</span></span>
    </template>
  </span>
</template>
