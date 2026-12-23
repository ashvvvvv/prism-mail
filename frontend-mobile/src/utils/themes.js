/**
 * PrismMail 三套完整视觉主题定义（曜石 / 清透 / 纸墨）与系统栏色彩映射。
 */

export const THEME_EDITIONS = [
  {
    id: 'v2',
    name: '曜石',
    subtitle: '极简高对比',
    lightVariant: 'porcelain',
    darkVariant: 'obsidian',
    lightSwatch: { bg: '#efefe9', sheet: '#fafaf8', accent: '#161619' },
    darkSwatch: { bg: '#08080a', sheet: '#0e0e11', accent: '#f4f4f6' }
  },
  {
    id: 'apple',
    name: '清透',
    subtitle: 'Cupertino',
    lightVariant: 'cupertino-light',
    darkVariant: 'cupertino-dark',
    lightSwatch: { bg: '#eef1f8', sheet: '#ffffff', accent: '#007aff' },
    darkSwatch: { bg: '#121318', sheet: '#1c1c1e', accent: '#0a84ff' }
  },
  {
    id: 'editorial',
    name: '纸墨',
    subtitle: '暖纸出版风',
    lightVariant: 'paper',
    darkVariant: 'espresso',
    lightSwatch: { bg: '#F5F2EB', sheet: '#FAF8F4', accent: '#C84B31' },
    darkSwatch: { bg: '#141311', sheet: '#171513', accent: '#E05A3F' }
  }
]

const EDITION_MAP = Object.fromEntries(THEME_EDITIONS.map((item) => [item.id, item]))

export const THEME_META = {
  obsidian: { edition: 'v2', isDark: true, barColor: '#0e0e11', canvasColor: '#08080a' },
  porcelain: { edition: 'v2', isDark: false, barColor: '#fafaf8', canvasColor: '#efefe9' },
  'cupertino-dark': { edition: 'apple', isDark: true, barColor: '#1c1c1e', canvasColor: '#121318' },
  'cupertino-light': { edition: 'apple', isDark: false, barColor: '#ffffff', canvasColor: '#f5f5f7' },
  espresso: { edition: 'editorial', isDark: true, barColor: '#171513', canvasColor: '#141311' },
  paper: { edition: 'editorial', isDark: false, barColor: '#FAF8F4', canvasColor: '#F5F2EB' }
}

export function normalizeEdition(raw) {
  if (raw === 'v2' || raw === 'apple' || raw === 'editorial') return raw
  return 'v2'
}

export function normalizeColorMode(raw) {
  if (raw === 'light' || raw === 'dark' || raw === 'system') return raw
  return 'system'
}

export function resolveThemeVariant(edition, colorMode) {
  const ed = EDITION_MAP[normalizeEdition(edition)] || EDITION_MAP.v2
  const mode = normalizeColorMode(colorMode)
  if (mode === 'light') return ed.lightVariant
  if (mode === 'dark') return ed.darkVariant
  const prefersDark =
    typeof window !== 'undefined' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-color-scheme: dark)').matches
  return prefersDark ? ed.darkVariant : ed.lightVariant
}

export function getThemeMeta(variant) {
  return THEME_META[variant] || THEME_META.obsidian
}
