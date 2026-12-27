import { describe, it, expect } from 'vitest'
import {
  THEME_EDITIONS,
  getThemeMeta,
  normalizeColorMode,
  normalizeEdition,
  resolveThemeVariant
} from './themes.js'

describe('themes.js — PrismMail editions', () => {
  it('exposes the same four editions as the web workspace', () => {
    expect(THEME_EDITIONS.map((e) => e.id)).toEqual(['v2', 'apple', 'editorial', 'decode'])
  })

  it('normalizes unknown editions and color modes safely', () => {
    expect(normalizeEdition('apple')).toBe('apple')
    expect(normalizeEdition('editorial')).toBe('editorial')
    expect(normalizeEdition('unknown')).toBe('v2')
    expect(normalizeColorMode('light')).toBe('light')
    expect(normalizeColorMode('dark')).toBe('dark')
    expect(normalizeColorMode('invalid')).toBe('system')
  })

  it('resolves exact light and dark variants for all editions', () => {
    expect(resolveThemeVariant('v2', 'light')).toBe('porcelain')
    expect(resolveThemeVariant('v2', 'dark')).toBe('obsidian')
    expect(resolveThemeVariant('apple', 'light')).toBe('cupertino-light')
    expect(resolveThemeVariant('apple', 'dark')).toBe('cupertino-dark')
    expect(resolveThemeVariant('editorial', 'light')).toBe('paper')
    expect(resolveThemeVariant('editorial', 'dark')).toBe('espresso')
    expect(resolveThemeVariant('decode', 'light')).toBe('day')
    expect(resolveThemeVariant('decode', 'dark')).toBe('night')
  })

  it('provides barColor and polarity metadata for every resolved variant', () => {
    for (const [variant, dark] of [
      ['obsidian', true],
      ['porcelain', false],
      ['cupertino-dark', true],
      ['cupertino-light', false],
      ['espresso', true],
      ['paper', false],
      ['day', false],
      ['night', true]
    ]) {
      const meta = getThemeMeta(variant)
      expect(meta.isDark).toBe(dark)
      expect(meta.barColor).toMatch(/^#[0-9a-fA-F]{6}$/)
    }
  })
})
