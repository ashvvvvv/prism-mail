/**
 * Pixel icon set for the Decode edition: 8×8 bitmaps drawn as crisp SVG rects.
 * Exported under the same names as the lucide icons they replace, so templates
 * keep working. Sizes snap to whole-pixel cells (16px or 12px) so edges stay sharp.
 */
import { h } from 'vue'

const B = {
  inbox: [
    '########',
    '#......#',
    '#......#',
    '###..###',
    '#.#..#.#',
    '#..##..#',
    '#......#',
    '########'
  ],
  star: [
    '...##...',
    '...##...',
    '########',
    '.######.',
    '..####..',
    '.######.',
    '.##..##.',
    '##....##'
  ],
  starLine: [
    '...##...',
    '...##...',
    '###..###',
    '.#....#.',
    '..#..#..',
    '.#.##.#.',
    '.##..##.',
    '##....##'
  ],
  send: [
    '...#####',
    '......##',
    '.....###',
    '....##.#',
    '...##..#',
    '..##....',
    '.##.....',
    '##......'
  ],
  page: [
    '.####...',
    '.#..##..',
    '.#...##.',
    '.#....#.',
    '.#.##.#.',
    '.#....#.',
    '.#.##.#.',
    '.######.'
  ],
  trash: [
    '..####..',
    '########',
    '.#....#.',
    '.#.##.#.',
    '.#.##.#.',
    '.#.##.#.',
    '.#....#.',
    '.######.'
  ],
  search: [
    '.####...',
    '##..##..',
    '#....#..',
    '#....#..',
    '##..##..',
    '.#####..',
    '.....##.',
    '......##'
  ],
  pen: [
    '.....##.',
    '#####.##',
    '#...###.',
    '#..###.#',
    '#.###..#',
    '#.##...#',
    '#......#',
    '########'
  ],
  pencil: [
    '......##',
    '.....#.#',
    '....###.',
    '...###..',
    '..###...',
    '.###....',
    '###.....',
    '##......'
  ],
  plus: [
    '........',
    '...##...',
    '...##...',
    '.######.',
    '.######.',
    '...##...',
    '...##...',
    '........'
  ],
  gear: [
    '...##...',
    '.######.',
    '.##..##.',
    '###..###',
    '###..###',
    '.##..##.',
    '.######.',
    '...##...'
  ],
  globe: [
    '..####..',
    '.#.##.#.',
    '########',
    '#..##..#',
    '#..##..#',
    '########',
    '.#.##.#.',
    '..####..'
  ],
  moon: [
    '..####..',
    '.##.....',
    '##......',
    '##......',
    '##......',
    '##.....#',
    '.##...##',
    '..####..'
  ],
  sun: [
    '#..##..#',
    '........',
    '..####..',
    '#.####.#',
    '#.####.#',
    '..####..',
    '........',
    '#..##..#'
  ],
  mail: [
    '........',
    '########',
    '##....##',
    '#.#..#.#',
    '#..##..#',
    '#......#',
    '########',
    '........'
  ],
  refresh: [
    '..####.#',
    '.#....##',
    '#....###',
    '#.......',
    '#.......',
    '#......#',
    '.#....#.',
    '..####..'
  ],
  reply: [
    '..#.....',
    '.##.....',
    '#######.',
    '.##....#',
    '..#....#',
    '.......#',
    '......#.',
    '........'
  ],
  copy: [
    '####....',
    '#..#....',
    '#.######',
    '#.#....#',
    '###....#',
    '..#....#',
    '..#....#',
    '..######'
  ],
  menu: [
    '........',
    '########',
    '........',
    '........',
    '########',
    '........',
    '........',
    '########'
  ],
  close: [
    '#......#',
    '.#....#.',
    '..#..#..',
    '...##...',
    '...##...',
    '..#..#..',
    '.#....#.',
    '#......#'
  ],
  timer: [
    '########',
    '.#....#.',
    '..#..#..',
    '...##...',
    '...##...',
    '..#..#..',
    '.#.##.#.',
    '########'
  ],
  check: [
    '........',
    '.......#',
    '......##',
    '#....##.',
    '##..##..',
    '.####...',
    '..##....',
    '........'
  ],
  at: [
    '.######.',
    '#......#',
    '#.####.#',
    '#.#..#.#',
    '#.#..#.#',
    '#.#####.',
    '#.......',
    '.######.'
  ]
}

// merge horizontal runs into rects for a light DOM
const RECTS = Object.fromEntries(Object.entries(B).map(([k, rows]) => {
  const rects = []
  rows.forEach((row, y) => {
    let x = 0
    while (x < row.length) {
      if (row[x] === '#') {
        let w = 1
        while (row[x + w] === '#') w++
        rects.push([x, y, w])
        x += w
      } else x++
    }
  })
  return [k, rects]
}))

export const PIXEL_ICON_NAMES = Object.keys(B)

// small utility icons render at 12px (1.5px cells) to stay light;
// navigation passes size=16 for the chunky 2px look
const sizeFromClass = (cls) => (/\b(w|h)-(4|5|6)\b/.test(cls) ? 16 : 12)

export const renderPixelIcon = (name, attrs = {}) => {
  const raw = String(attrs.class || '')
  const size = attrs.size ? Number(attrs.size) : sizeFromClass(raw)
  const cls = raw.split(/\s+/).filter(c => c && !/^(w|h)-/.test(c) && !/^stroke-/.test(c)).join(' ')
  return h(
    'svg',
    {
      width: size,
      height: size,
      viewBox: '0 0 8 8',
      fill: 'currentColor',
      'shape-rendering': 'crispEdges',
      'aria-hidden': 'true',
      class: ['flex-shrink-0', cls],
      style: attrs.style
    },
    (RECTS[name] || []).map(([x, y, w]) => h('rect', { x, y, width: w, height: 1 }))
  )
}

const make = (name) => {
  const C = (props, { attrs }) => renderPixelIcon(name, attrs)
  C.displayName = `Pixel_${name}`
  C.inheritAttrs = false
  return C
}

// lucide-compatible names
export const Inbox = make('inbox')
export const Send = make('send')
export const FileText = make('page')
export const Trash2 = make('trash')
export const Search = make('search')
export const PenLine = make('pen')
export const Pencil = make('pencil')
export const Plus = make('plus')
export const Settings = make('gear')
export const Globe = make('globe')
export const Moon = make('moon')
export const Sun = make('sun')
export const MailPlus = make('mail')
export const RotateCw = make('refresh')
export const RefreshCw = make('refresh')
export const Reply = make('reply')
export const Copy = make('copy')
export const Menu = make('menu')
export const X = make('close')
export const Timer = make('timer')
export const Check = make('check')
export const AtSign = make('at')

// Star switches between outline and solid via the lucide-style `fill` attr
export const Star = (props, { attrs }) =>
  renderPixelIcon('star', attrs)
Star.displayName = 'Pixel_star'
Star.inheritAttrs = false
