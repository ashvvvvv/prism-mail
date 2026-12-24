<script setup>
/**
 * DecodeField — the edition's pixel "decoding" texture.
 *  - mode="sphere": a slowly turning globe of mail glyphs (@ # * { } ...) in the accent blue.
 *  - mode="dither": an ordered-dither (Bayer 4x4) organic field drawn as square pixels,
 *    revealed once on mount by sweeping the threshold.
 * Colours are read from CSS variables so day/night switches repaint automatically.
 */
import { ref, onMounted, onBeforeUnmount, watch } from 'vue'

const props = defineProps({
  mode: { type: String, default: 'dither' },
  seed: { type: Number, default: 7 },
  cell: { type: Number, default: 3 },
  // dither: where the mass of the field sits (0..1 of width/height)
  focusX: { type: Number, default: 0.62 },
  focusY: { type: Number, default: 0.42 },
  spread: { type: Number, default: 0.55 },
  ink: { type: String, default: '--pixel-ink' },
  glyphs: { type: String, default: '@#*{}<>/+=●▲' },
  animate: { type: Boolean, default: true }
})

const wrapRef = ref(null)
const canvasRef = ref(null)
let ro = null
let mo = null
let raf = 0
let revealStart = 0
let width = 0
let height = 0
let dpr = 1

const prefersReducedMotion = () =>
  typeof window !== 'undefined' && window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches

const cssVar = (name, fallback) => {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim()
  return v || fallback
}

// ---- deterministic noise -------------------------------------------------
const hash2 = (x, y, s) => {
  let h = (x * 374761393 + y * 668265263 + s * 2147483647) | 0
  h = (h ^ (h >>> 13)) * 1274126177
  h = h ^ (h >>> 16)
  return ((h >>> 0) % 10000) / 10000
}
const smooth = (t) => t * t * (3 - 2 * t)
const valueNoise = (x, y, s) => {
  const xi = Math.floor(x)
  const yi = Math.floor(y)
  const xf = smooth(x - xi)
  const yf = smooth(y - yi)
  const a = hash2(xi, yi, s)
  const b = hash2(xi + 1, yi, s)
  const c = hash2(xi, yi + 1, s)
  const d = hash2(xi + 1, yi + 1, s)
  return a + (b - a) * xf + (c - a) * yf + (a - b - c + d) * xf * yf
}
const fbm = (x, y, s) => valueNoise(x, y, s) * 0.6 + valueNoise(x * 2.1, y * 2.1, s + 11) * 0.28 + valueNoise(x * 4.3, y * 4.3, s + 23) * 0.12

const BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5].map(v => (v + 0.5) / 16)

let ditherCells = null // cached [{x,y,v}] where v = field value

const buildDither = () => {
  const c = props.cell
  const cols = Math.ceil(width / c)
  const rows = Math.ceil(height / c)
  const cells = []
  const aspect = width / Math.max(1, height)
  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < cols; i++) {
      const u = i / cols
      const v = j / rows
      const dx = (u - props.focusX) * aspect
      const dy = v - props.focusY
      const dist = Math.sqrt(dx * dx + dy * dy) / props.spread
      const mask = Math.max(0, 1 - dist * dist)
      const n = fbm(u * 5.2, v * 5.2, props.seed)
      const val = Math.min(1, Math.max(0, (n * 1.25 - 0.18) * mask * 1.35))
      if (val <= 0.02) continue
      const thr = BAYER[(j % 4) * 4 + (i % 4)]
      cells.push({ x: i * c, y: j * c, val, thr })
    }
  }
  ditherCells = cells
}

const drawDither = (progress = 1) => {
  const ctx = canvasRef.value?.getContext('2d')
  if (!ctx) return
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, width, height)
  if (!ditherCells) buildDither()
  const ink = cssVar(props.ink, '#121212')
  const accent = cssVar('--accent', '#1783ff')
  const c = props.cell
  const size = Math.max(1, c - (c >= 3 ? 0.6 : 0))
  ctx.fillStyle = ink
  const gate = progress
  for (const p of ditherCells) {
    if (p.val <= p.thr) continue
    // reveal sweeps the bayer threshold, so pixels arrive in dithered order
    if (p.thr > gate) continue
    ctx.fillRect(p.x, p.y, size, size)
  }
  // a few accent pixels at the densest edge
  ctx.fillStyle = accent
  let placed = 0
  for (let k = 0; k < ditherCells.length && placed < 6; k += 97) {
    const p = ditherCells[k]
    if (p.val > 0.55 && p.thr <= gate && hash2(p.x, p.y, props.seed) > 0.6) {
      ctx.fillRect(p.x, p.y, size, size)
      placed++
    }
  }
}

// ---- glyph sphere -----------------------------------------------------------
let spherePoints = null
const buildSphere = () => {
  const n = 340
  const pts = []
  const golden = Math.PI * (3 - Math.sqrt(5))
  const g = [...props.glyphs]
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / (n - 1)) * 2
    const r = Math.sqrt(1 - y * y)
    const theta = golden * i
    const pick = hash2(i, 3, props.seed)
    pts.push({
      x: Math.cos(theta) * r,
      y,
      z: Math.sin(theta) * r,
      glyph: pick > 0.42 ? '●' : g[Math.floor(hash2(i, 9, props.seed) * g.length)],
      scale: 0.75 + hash2(i, 5, props.seed) * 0.5
    })
  }
  spherePoints = pts
}

const drawSphere = (t) => {
  const ctx = canvasRef.value?.getContext('2d')
  if (!ctx) return
  if (!spherePoints) buildSphere()
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, width, height)
  const accent = cssVar('--accent', '#1783ff')
  const cx = width / 2
  const cy = height / 2
  const R = Math.min(width, height) * 0.42
  const a = t * 0.00012
  const tilt = -0.32
  const ca = Math.cos(a)
  const sa = Math.sin(a)
  const ct = Math.cos(tilt)
  const st = Math.sin(tilt)
  const base = Math.max(7, R * 0.085)
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillStyle = accent
  const projected = spherePoints.map(p => {
    const x1 = p.x * ca + p.z * sa
    const z1 = -p.x * sa + p.z * ca
    const y2 = p.y * ct - z1 * st
    const z2 = p.y * st + z1 * ct
    return { ...p, px: cx + x1 * R, py: cy + y2 * R, depth: z2 }
  }).sort((p, q) => p.depth - q.depth)
  for (const p of projected) {
    const front = (p.depth + 1) / 2 // 0 back .. 1 front
    ctx.globalAlpha = 0.12 + front * 0.88
    const sz = base * p.scale * (0.55 + front * 0.6)
    if (p.glyph === '●') {
      ctx.beginPath()
      ctx.arc(p.px, p.py, sz * 0.32, 0, Math.PI * 2)
      ctx.fill()
    } else {
      ctx.font = `500 ${sz}px "Geist Mono", ui-monospace, monospace`
      ctx.fillText(p.glyph, p.px, p.py)
    }
  }
  ctx.globalAlpha = 1
}

// ---- lifecycle --------------------------------------------------------------
const resize = () => {
  const el = wrapRef.value
  const cv = canvasRef.value
  if (!el || !cv) return
  const rect = el.getBoundingClientRect()
  width = Math.max(1, Math.round(rect.width))
  height = Math.max(1, Math.round(rect.height))
  dpr = Math.min(2, window.devicePixelRatio || 1)
  cv.width = Math.round(width * dpr)
  cv.height = Math.round(height * dpr)
  cv.style.width = `${width}px`
  cv.style.height = `${height}px`
  ditherCells = null
  paintStatic()
}

const paintStatic = () => {
  if (props.mode === 'sphere') {
    drawSphere(performance.now())
  } else {
    drawDither(revealStart ? Math.min(1, (performance.now() - revealStart) / 700) : 1)
  }
}

const loop = (now) => {
  if (document.hidden) {
    raf = requestAnimationFrame(loop)
    return
  }
  if (props.mode === 'sphere') {
    drawSphere(now)
    raf = requestAnimationFrame(loop)
  } else {
    const p = Math.min(1, (now - revealStart) / 700)
    drawDither(p)
    if (p < 1) raf = requestAnimationFrame(loop)
    else raf = 0
  }
}

const start = () => {
  cancelAnimationFrame(raf)
  if (!props.animate || prefersReducedMotion()) {
    revealStart = 0
    paintStatic()
    return
  }
  revealStart = performance.now()
  raf = requestAnimationFrame(loop)
}

onMounted(() => {
  resize()
  ro = new ResizeObserver(() => resize())
  ro.observe(wrapRef.value)
  mo = new MutationObserver(() => paintStatic())
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  if (document.fonts?.ready) document.fonts.ready.then(() => paintStatic())
  start()
})

onBeforeUnmount(() => {
  cancelAnimationFrame(raf)
  ro?.disconnect()
  mo?.disconnect()
})

watch(() => [props.mode, props.seed], () => {
  ditherCells = null
  spherePoints = null
  start()
})
</script>

<template>
  <div ref="wrapRef" class="relative overflow-hidden" aria-hidden="true">
    <canvas ref="canvasRef" class="absolute inset-0 block" />
  </div>
</template>
