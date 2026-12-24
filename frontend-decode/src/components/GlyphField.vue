<script setup>
/**
 * GlyphField — the Decode edition's character-grid surface.
 *
 * shape:
 *   noise  — an organic horizontal mass
 *   text   — any string rendered as a mask (a count, "@", "★" ...)
 *   sphere — a lit, slowly spinning planet, optionally with an orbit ring
 *   wave   — a flowing band
 * tone picks the colour world (see glyphTones.js); set picks the alphabet.
 * Density maps to glyphs: faint marks → low glyphs → dense glyphs → solid dots.
 * The mass decodes left-to-right on mount; afterwards sphere/wave keep moving
 * slowly and text/noise only flicker a few cells. Pauses off-screen, hidden
 * tabs and under prefers-reduced-motion.
 */
import { ref, computed, onMounted, onBeforeUnmount, watch } from 'vue'
import { TONES, SETS } from './glyphTones'

const props = defineProps({
  tone: { type: String, default: 'blue' },
  set: { type: String, default: 'code' },
  shape: { type: String, default: '' }, // '' = text when `mask` is set, else noise
  mask: { type: String, default: '' },
  maskScale: { type: Number, default: 0.82 },
  maskWeight: { type: Number, default: 800 },
  cell: { type: Number, default: 14 },
  seed: { type: Number, default: 3 },
  focusX: { type: Number, default: 0.62 },
  focusY: { type: Number, default: 0.5 },
  spread: { type: Number, default: 0.42 },
  ring: { type: Boolean, default: false },
  trail: { type: Number, default: 0 },
  compactFocusX: { type: Number, default: null },
  paintBg: { type: Boolean, default: true },
  animate: { type: Boolean, default: true },
  ambient: { type: Boolean, default: true }
})

const wrapRef = ref(null)
const canvasRef = ref(null)
const toneDef = computed(() => TONES[props.tone] || TONES.blue)
const shapeName = computed(() => props.shape || (props.mask ? 'text' : 'noise'))
const moving = computed(() => shapeName.value === 'sphere' || shapeName.value === 'wave')

let ro = null
let mo = null
let io = null
let visible = true
let raf = 0
let tick = 0
let startAt = 0
let lastAmbient = 0
let phase = 0
let width = 0
let height = 0
let dpr = 1
let cells = null
let cols = 0
let rows = 0
let cov = null

const reduced = () =>
  typeof window !== 'undefined' && window.matchMedia?.('(prefers-reduced-motion: reduce)').matches

const hash2 = (x, y, s) => {
  let h = (x * 374761393 + y * 668265263 + s * 2147483647) | 0
  h = (h ^ (h >>> 13)) * 1274126177
  h = h ^ (h >>> 16)
  return ((h >>> 0) % 10000) / 10000
}
const smooth = (t) => t * t * (3 - 2 * t)
const vnoise = (x, y, s) => {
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
const fbm = (x, y, s) => vnoise(x, y, s) * 0.6 + vnoise(x * 2.1, y * 2.1, s + 11) * 0.28 + vnoise(x * 4.3, y * 4.3, s + 23) * 0.12
const SCRAMBLE = '#*{}<>/=+@[]'
const LIGHT = (() => { const l = [-0.5, -0.58, 0.64]; const n = Math.hypot(...l); return l.map(v => v / n) })()

const coverageFromMask = (fx) => {
  const S = 4
  const w = cols * S
  const h = rows * S
  const off = document.createElement('canvas')
  off.width = w
  off.height = h
  const ctx = off.getContext('2d', { willReadFrequently: true })
  const family = `Inter, "Segoe UI Symbol", "Apple Symbols", "Microsoft YaHei", sans-serif`
  const target = h * props.maskScale
  ctx.font = `${props.maskWeight} ${target}px ${family}`
  const m = ctx.measureText(props.mask)
  const glyphH = (m.actualBoundingBoxAscent || target * 0.72) + (m.actualBoundingBoxDescent || 0)
  let size = target * (target / Math.max(1, glyphH))
  ctx.font = `${props.maskWeight} ${size}px ${family}`
  let m2 = ctx.measureText(props.mask)
  // keep wide strings inside the field
  const maxW = w * 0.92
  if (m2.width > maxW) {
    size *= maxW / m2.width
    ctx.font = `${props.maskWeight} ${size}px ${family}`
    m2 = ctx.measureText(props.mask)
  }
  const asc = m2.actualBoundingBoxAscent || size * 0.72
  const desc = m2.actualBoundingBoxDescent || 0
  let cx = w * fx
  cx = Math.min(Math.max(cx, m2.width / 2 + w * 0.02), w - m2.width / 2 - w * 0.02)
  ctx.fillStyle = '#fff'
  ctx.fillText(props.mask, cx - m2.width / 2, h * props.focusY + (asc - desc) / 2)
  const data = ctx.getImageData(0, 0, w, h).data
  const out = new Float32Array(cols * rows)
  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < cols; i++) {
      let sum = 0
      for (let y = 0; y < S; y++) {
        const row = (j * S + y) * w
        for (let x = 0; x < S; x++) sum += data[(row + i * S + x) * 4 + 3]
      }
      out[j * cols + i] = sum / (S * S * 255)
    }
  }
  return out
}

// density + a stable glyph hash for each cell
const sample = (i, j, fx, compact) => {
  const u = (i + 0.5) / cols
  const v = (j + 0.5) / rows
  const n = fbm(u * 6, v * 6, props.seed)
  const shape = shapeName.value
  if (shape === 'text') {
    const k = cov[j * cols + i]
    if (k > 0 && k < 1) return [Math.max(0, Math.min(1, k * 1.05 + (n - 0.5) * 0.5)), 0]
    if (k >= 1) return [1, 0]
    const l = i > 0 ? cov[j * cols + i - 1] : 0
    const r = i < cols - 1 ? cov[j * cols + i + 1] : 0
    const t = j > 0 ? cov[(j - 1) * cols + i] : 0
    const b = j < rows - 1 ? cov[(j + 1) * cols + i] : 0
    return [l + r + t + b > 0 ? 0.16 + n * 0.2 : 0, 0]
  }
  if (shape === 'sphere') {
    const R = props.spread * Math.min(width, height)
    const px = u * width
    const py = v * height
    const cx = fx * width
    const cy = props.focusY * height
    const dx = (px - cx) / R
    const dy = (py - cy) / R
    const r2 = dx * dx + dy * dy
    let ringD = 0
    let ringFront = false
    if (props.ring) {
      const a = -0.36
      const rx = dx * Math.cos(a) - dy * Math.sin(a)
      const ry = (dx * Math.sin(a) + dy * Math.cos(a)) * 3.4
      const rr = Math.sqrt(rx * rx + ry * ry)
      const band = Math.abs(rr - 1.62)
      if (band < 0.09) {
        ringD = 0.46 + (1 - band / 0.09) * 0.22
        ringFront = ry > 0
      }
    }
    if (r2 <= 1) {
      if (ringD && ringFront) return [ringD, 7, false]
      const z = Math.sqrt(1 - r2)
      const lam = Math.max(0, dx * LIGHT[0] + dy * LIGHT[1] + z * LIGHT[2])
      const lon = Math.atan2(dx, z) + phase
      const lat = Math.asin(Math.max(-1, Math.min(1, dy)))
      const tex = fbm(lon * 1.6 + 10, lat * 2.4 + 10, props.seed)
      // the night side stays solid enough to keep the silhouette readable
      const d = Math.max(0.42, Math.min(1, 0.3 + lam * 0.78 + (tex - 0.5) * 0.5))
      return [d, Math.floor(lon * 6) * 31 + Math.floor(lat * 6), lam < 0.38]
    }
    if (ringD) return [ringD, 7, false]
    // soft atmosphere just outside the limb
    if (r2 < 1.12) return [0.14, 0]
    return [0, 0]
  }
  if (shape === 'wave') {
    const w1 = props.focusY + 0.17 * Math.sin(u * Math.PI * 2 * 1.15 + phase * 3) + 0.05 * Math.sin(u * Math.PI * 2 * 3.1 + phase * 5)
    const w2 = props.focusY + 0.22 * Math.sin(u * Math.PI * 2 * 0.8 - phase * 2 + 1.7)
    const th = props.spread * 0.5
    const d1 = Math.max(0, 1 - Math.abs(v - w1) / th)
    const d2 = Math.max(0, 1 - Math.abs(v - w2) / (th * 0.55)) * 0.7
    const d = Math.max(d1, d2)
    return [Math.min(1, Math.pow(d, 0.7) * (0.75 + n * 0.5)), Math.floor(u * cols + phase * 40)]
  }
  // noise: elongated horizontal mass
  const dx = (u - fx) / (compact ? Math.max(props.spread, 0.22) : props.spread)
  const dy = (v - props.focusY) / 0.62
  const mask = Math.max(0, 1 - (dx * dx + dy * dy))
  return [Math.max(0, Math.min(1, (n * 1.4 - 0.18) * Math.sqrt(mask) * 1.55)), 0]
}

const build = (keepDelays = false) => {
  const set = SETS[props.set] || SETS.code
  const compact = width < 560
  const fx = compact && props.compactFocusX != null ? props.compactFocusX : props.focusX
  if (!keepDelays || !cells) {
    cols = Math.max(1, Math.floor(width / (props.cell * 0.78)))
    rows = Math.max(1, Math.floor(height / props.cell))
    cov = shapeName.value === 'text' && props.mask ? coverageFromMask(fx) : null
  }
  const prev = cells
  const out = new Array(cols * rows)
  for (let j = 0; j < rows; j++) {
    for (let i = 0; i < cols; i++) {
      const idx = j * cols + i
      const [d, g, shade] = sample(i, j, fx, compact)
      const h = hash2(i + g, j, props.seed)
      let kind = 'faint'
      let ch = set.faint[Math.floor(hash2(i, j, props.seed) * set.faint.length)]
      let deep = false
      if (shade) {
        // the planet's night side: dense glyphs in the tone's shade colour
        kind = 'mid'
        ch = set.mid[Math.floor(h * set.mid.length)]
        deep = 'shade'
      } else if (d >= 0.72) {
        kind = 'dot'
        ch = set.dot
      } else if (d >= 0.4) {
        kind = 'mid'
        ch = set.mid[Math.floor(h * set.mid.length)]
        if (hash2(i + g, j, props.seed + 5) > 0.84) { ch = '▲'; deep = true }
      } else if (d >= 0.12) {
        kind = 'low'
        ch = set.low[Math.floor(h * set.low.length)]
        if (hash2(i + g, j, props.seed + 9) > 0.92) { ch = '▲'; deep = true }
      }
      const delay = keepDelays && prev?.[idx] ? prev[idx].delay : (i / cols) * 620 + hash2(i, j, props.seed + 3) * 260
      out[idx] = { i, j, kind, ch, deep, delay }
    }
  }
  if (props.trail > 0 && !compact) {
    const row = Math.round(rows * props.focusY + rows * 0.08)
    let col = Math.floor(cols * (fx - props.spread * 0.9))
    let gap = 2
    for (let t = 0; t < props.trail && col > 1; t++) {
      for (const dc of [0, 1]) {
        const k = row * cols + (col - dc)
        if (out[k] && out[k].kind === 'faint') out[k] = { ...out[k], kind: 'dot', ch: '●', delay: (col / cols) * 620 }
      }
      col -= gap + 2
      gap = Math.round(gap * 1.6)
    }
  }
  cells = out
}

const draw = (now) => {
  const ctx = canvasRef.value?.getContext('2d')
  if (!ctx) return
  if (!cells) build()
  const t = toneDef.value
  const set = SETS[props.set] || SETS.code
  const cw = width / cols
  const chh = height / rows
  const since = startAt ? now - startAt : Infinity
  const fontPx = Math.round(props.cell * 0.74)
  const font = `500 ${fontPx}px "Geist Mono", ui-monospace, "Segoe UI Symbol", monospace`
  const dotFont = `700 ${Math.round(props.cell * 0.95)}px "Segoe UI Symbol", "Apple Symbols", sans-serif`
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, width, height)
  ctx.font = font
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  const flicker = Math.floor(tick)
  for (const p of cells) {
    const x = (p.i + 0.5) * cw
    const y = (p.j + 0.5) * chh
    if (p.kind === 'faint') {
      ctx.globalAlpha = t.faint
      ctx.fillStyle = t.fg
      ctx.fillText(p.ch, x, y)
      continue
    }
    if (since < p.delay) continue
    if (since < p.delay + 240) {
      ctx.globalAlpha = 0.7
      ctx.fillStyle = t.fg
      ctx.fillText(SCRAMBLE[Math.floor(hash2(p.i, p.j, Math.floor(since / 55)) * SCRAMBLE.length)], x, y)
      continue
    }
    if (p.kind !== 'dot' && props.ambient && !moving.value && hash2(p.i, p.j, flicker) > 0.988) {
      ctx.globalAlpha = 0.85
      ctx.fillStyle = t.fg
      ctx.fillText(SCRAMBLE[Math.floor(hash2(p.j, p.i, flicker) * SCRAMBLE.length)], x, y)
      continue
    }
    if (p.kind === 'dot') {
      ctx.globalAlpha = 1
      ctx.fillStyle = t.dot
      if (set.dot === '●') {
        ctx.beginPath()
        ctx.arc(x, y, Math.min(cw, chh) * 0.42, 0, Math.PI * 2)
        ctx.fill()
      } else if (set.dot === '█') {
        ctx.fillRect(x - cw / 2 + 0.5, y - chh / 2 + 0.5, cw - 1, chh - 1)
      } else {
        ctx.font = dotFont
        ctx.fillText(set.dot, x, y)
        ctx.font = font
      }
      continue
    }
    ctx.globalAlpha = p.kind === 'mid' ? 1 : 0.62
    ctx.fillStyle = p.deep === 'shade' ? t.shade : p.deep ? t.deep : t.fg
    ctx.fillText(p.ch, x, y)
  }
  ctx.globalAlpha = 1
}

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
  cells = null
  draw(performance.now())
}

const REVEAL = 1200
const loop = (now) => {
  if (!wrapRef.value?.isConnected) return
  if (!document.hidden && visible) {
    if (startAt && now - startAt < REVEAL) {
      if (moving.value) { phase = (now - startAt) * 0.00022; build(true) }
      draw(now)
    } else if (props.ambient && now - lastAmbient > (moving.value ? 90 : 160)) {
      lastAmbient = now
      tick += 1
      if (moving.value) { phase = (now - (startAt || 0)) * 0.00022; build(true) }
      draw(now)
    }
  }
  if ((startAt && now - startAt < REVEAL) || props.ambient) raf = requestAnimationFrame(loop)
}

const start = () => {
  cancelAnimationFrame(raf)
  if (!props.animate || reduced()) {
    startAt = 0
    draw(performance.now())
    return
  }
  startAt = performance.now()
  raf = requestAnimationFrame(loop)
}

onMounted(() => {
  resize()
  ro = new ResizeObserver(() => resize())
  ro.observe(wrapRef.value)
  mo = new MutationObserver(() => draw(performance.now()))
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] })
  io = new IntersectionObserver((entries) => { visible = entries.some(e => e.isIntersecting) })
  io.observe(wrapRef.value)
  if (document.fonts?.ready) document.fonts.ready.then(() => { cells = null; draw(performance.now()) })
  start()
})

onBeforeUnmount(() => {
  cancelAnimationFrame(raf)
  ro?.disconnect()
  mo?.disconnect()
  io?.disconnect()
})

watch(() => [props.mask, props.seed, props.tone, props.set, props.shape], () => {
  cells = null
  start()
})
</script>

<template>
  <div
    ref="wrapRef"
    class="absolute inset-0 overflow-hidden"
    :style="paintBg ? { background: toneDef.bg } : undefined"
    aria-hidden="true"
  >
    <canvas ref="canvasRef" class="absolute inset-0 block" />
  </div>
</template>
