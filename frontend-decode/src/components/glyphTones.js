/**
 * Glyph tones & sets for the Decode edition.
 * Tones borrow the brand's core blue, deep navy, cyan and the four secondary
 * pastels; every surface keeps one ink colour and one "deep" accent glyph.
 */
export const TONES = {
  blue: { shade: '#0a4a9c', bg: 'var(--glyph-bg)', fg: '#ffffff', dot: '#ffffff', deep: '#002e58', faint: 0.24, text: '#ffffff', sub: 'rgba(255,255,255,0.78)', chip: 'rgba(255,255,255,0.16)' },
  navy: { shade: '#1783ff', bg: '#002e58', fg: '#91d4ff', dot: '#ffffff', deep: '#00f6ff', faint: 0.22, text: '#ffffff', sub: 'rgba(145,212,255,0.85)', chip: 'rgba(145,212,255,0.16)' },
  cyan: { shade: '#005a9e', bg: '#00a1ff', fg: '#ffffff', dot: '#ffffff', deep: '#002e58', faint: 0.24, text: '#ffffff', sub: 'rgba(255,255,255,0.8)', chip: 'rgba(255,255,255,0.18)' },
  lemon: { shade: 'rgba(18,18,18,0.42)', bg: 'var(--tone-lemon)', fg: '#121212', dot: '#121212', deep: '#1783ff', faint: 0.2, text: '#121212', sub: 'rgba(18,18,18,0.62)', chip: 'rgba(18,18,18,0.08)' },
  lime: { shade: 'rgba(18,18,18,0.42)', bg: 'var(--tone-lime)', fg: '#121212', dot: '#121212', deep: '#1783ff', faint: 0.2, text: '#121212', sub: 'rgba(18,18,18,0.62)', chip: 'rgba(18,18,18,0.08)' },
  lilac: { shade: 'rgba(18,18,18,0.42)', bg: 'var(--tone-lilac)', fg: '#121212', dot: '#121212', deep: '#1783ff', faint: 0.2, text: '#121212', sub: 'rgba(18,18,18,0.62)', chip: 'rgba(18,18,18,0.08)' },
  blush: { shade: 'rgba(18,18,18,0.42)', bg: 'var(--tone-blush)', fg: '#121212', dot: '#121212', deep: '#1783ff', faint: 0.2, text: '#121212', sub: 'rgba(18,18,18,0.62)', chip: 'rgba(18,18,18,0.08)' },
  ink: { shade: '#3a3d42', bg: '#121212', fg: '#ffffff', dot: '#ffffff', deep: '#1a8bff', faint: 0.22, text: '#ffffff', sub: 'rgba(255,255,255,0.7)', chip: 'rgba(255,255,255,0.12)' }
}

export const SETS = {
  code: { faint: ['/', '/', "'", '·', '/', "'"], low: ['{', '}', '[', ']', '<', '>', '/', '='], mid: ['#', '#', '@', '*', '+', '#'], dot: '●' },
  stars: { faint: ['·', "'", '·', '.', '+'], low: ['·', '+', '✦', '·', '+'], mid: ['✦', '★', '*', '✦'], dot: '★' },
  arrows: { faint: ['-', '·', '-', '/'], low: ['›', '-', '›', '·'], mid: ['»', '→', '↗', '>'], dot: '●' },
  blocks: { faint: ['·', '.', '·'], low: ['░', '·', '░'], mid: ['▒', '▓', '▒'], dot: '█' },
  cross: { faint: ['/', '·', '\\', '·'], low: ['·', '-', '/', '+'], mid: ['×', '+', 'x', '×'], dot: '●' },
  mail: { faint: ['·', '/', '·', "'"], low: ['@', '.', ':', '-'], mid: ['@', '#', '@', '&'], dot: '●' }
}

/** Each folder gets its own colour world, symbol and glyph set. */
export const FOLDER_LOOK = {
  inbox: { tone: 'blue', symbol: '@', set: 'code' },
  starred: { tone: 'lemon', symbol: '★', set: 'stars' },
  sent: { tone: 'lime', symbol: '↗', set: 'arrows' },
  drafts: { tone: 'lilac', symbol: '✎', set: 'blocks' },
  quarantine: { tone: 'navy', symbol: '!', set: 'cross' },
  trash: { tone: 'blush', symbol: '×', set: 'cross' }
}

export const folderLook = (folder) => FOLDER_LOOK[folder] || FOLDER_LOOK.inbox
export const tone = (name) => TONES[name] || TONES.blue
