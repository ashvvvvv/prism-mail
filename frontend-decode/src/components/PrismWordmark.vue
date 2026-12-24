<script setup>
/** Perforated stamp with a pixel "@" + plain wordmark. Pass `mark-only` for the stamp alone. */
let seq = 0
defineProps({
  markOnly: { type: Boolean, default: false },
  size: { type: Number, default: 22 }
})
const maskId = `pm-stamp-${++seq}-${Math.random().toString(36).slice(2, 7)}`
const HOLES = [2, 6, 10, 14, 18, 22].flatMap(v => [[v, 0], [v, 24], [0, v], [24, v]])
const AT = 'M6 4h12v2h-12zM4 6h2v2h-2zM18 6h2v2h-2zM4 8h2v2h-2zM8 8h8v2h-8zM18 8h2v2h-2zM4 10h2v2h-2zM8 10h2v2h-2zM14 10h2v2h-2zM18 10h2v2h-2zM4 12h2v2h-2zM8 12h2v2h-2zM14 12h2v2h-2zM18 12h2v2h-2zM4 14h2v2h-2zM8 14h10v2h-10zM4 16h2v2h-2zM6 18h12v2h-12z'
</script>

<template>
  <span class="inline-flex items-center gap-2 select-none" aria-label="PrismMail" role="img">
    <svg :width="size" :height="size" viewBox="0 0 24 24" fill="none" class="flex-shrink-0" shape-rendering="crispEdges">
      <defs>
        <mask :id="maskId">
          <rect width="24" height="24" fill="#fff" />
          <g fill="#000" shape-rendering="auto">
            <circle v-for="([cx, cy], i) in HOLES" :key="i" :cx="cx" :cy="cy" r="1.25" />
          </g>
        </mask>
      </defs>
      <rect width="24" height="24" rx="1.5" fill="var(--glyph-bg)" :mask="`url(#${maskId})`" />
      <path fill="#ffffff" :d="AT" />
      <rect x="18" y="4" width="2" height="2" fill="#f4f9a7" />
    </svg>
    <span
      v-if="!markOnly"
      class="text-[15px] font-semibold tracking-[-0.025em] leading-none text-[var(--text-primary)]"
    >PrismMail</span>
  </span>
</template>
