import type { DockShip } from './dock'

export interface CatalogShip {
  id: number
  group: number
  name: string
  rarity: number
  icon?: string
  type: number
  type_name: string
  nation: string
  collectible: boolean
}

export interface DockEntry {
  key: string
  ship?: DockShip
  catalog?: CatalogShip
  group: number
  name: string
  rarity: number
  hull: string
  faction: string
  level: number
  star: number
  icon?: string
  order: number
}

export const clean = (text: string) => text.replace(/\s+/g, ' ').trim()

export const collectible = (ship: CatalogShip) => ship.collectible && !/\(Retrofit\)$/.test(clean(ship.name))

const hullOf: Record<string, string> = {
  Destroyer: 'DD',
  DDG: 'DD',
  'Light Cruiser': 'CL',
  'Heavy Cruiser': 'CA',
  'Large Cruiser': 'CA',
  Battleship: 'BB',
  Battlecruiser: 'BB',
  'Aviation Battleship': 'BB',
  Monitor: 'BB',
  'Aircraft Carrier': 'CV',
  'Light Carrier': 'CV',
  Submarine: 'SS',
  'Aviation Submarine': 'SS',
  Repair: 'AUX',
  'Munition Ship': 'AUX',
  'Sailing Frigate': 'IX',
}

export const hulls = [
  { value: 'DD', label: 'DD' },
  { value: 'CL', label: 'CL' },
  { value: 'CA', label: 'CA' },
  { value: 'BB', label: 'BB' },
  { value: 'CV', label: 'CV' },
  { value: 'SS', label: 'SS' },
  { value: 'AUX', label: 'Aux' },
  { value: 'IX', label: 'Sail' },
]

export const hull = (type: string) => hullOf[clean(type)] ?? 'AUX'

const mainFactions = [
  'Eagle Union',
  'Royal Navy',
  'Sakura Empire',
  'Iron Blood',
  'Dragon Empery',
  'Sardegna Empire',
  'Northern Parliament',
  'Iris Libre',
  'Vichya Dominion',
  'Tempesta',
]

export const factions = [
  ...mainFactions.map((name) => ({ value: name, label: name })),
  { value: 'META', label: 'META' },
  { value: 'Collab', label: 'Collab' },
  { value: 'Other', label: 'Other' },
]

export function faction(nation: string): string {
  const name = clean(nation)
  if (mainFactions.includes(name)) return name
  if (name === '???') return 'META'
  if (name === '' || name === 'Misc' || name === 'Neptune' || name === 'Tulipa') return 'Other'
  return 'Collab'
}

export const rarities = [
  { value: 2, label: 'N', color: '#9aa3ad' },
  { value: 3, label: 'R', color: '#4f9be8' },
  { value: 4, label: 'SR', color: '#9b62e8' },
  { value: 5, label: 'SSR', color: '#e0a420' },
  { value: 6, label: 'UR', color: '#e0508f' },
]

export type Extra = 'locked' | 'unlocked' | 'oath' | 'fleet' | 'idle' | 'maxlb' | 'notmaxlb' | 'lv120'

export const extras: { value: Extra; label: string; test: (ship: DockShip) => boolean }[] = [
  { value: 'locked', label: 'Locked', test: (s) => s.locked },
  { value: 'unlocked', label: 'Unlocked', test: (s) => !s.locked },
  { value: 'oath', label: 'Oath', test: (s) => s.married },
  { value: 'fleet', label: 'In a fleet', test: (s) => s.fleet > 0 },
  { value: 'idle', label: 'Not in a fleet', test: (s) => s.fleet === 0 },
  { value: 'maxlb', label: 'Max limit break', test: (s) => s.star >= s.max_star },
  { value: 'notmaxlb', label: 'Not max limit break', test: (s) => s.star < s.max_star },
  { value: 'lv120', label: 'Lv.120+', test: (s) => s.level >= 120 },
]

export type Sort = 'level' | 'rarity' | 'new' | 'name' | 'star'

export const sorts: { value: Sort; label: string }[] = [
  { value: 'level', label: 'Lv.' },
  { value: 'rarity', label: 'Rarity' },
  { value: 'new', label: 'New' },
  { value: 'star', label: 'Stars' },
  { value: 'name', label: 'Name' },
]

const compare: Record<Sort, (a: DockEntry, b: DockEntry) => number> = {
  level: (a, b) => a.level - b.level || a.rarity - b.rarity,
  rarity: (a, b) => a.rarity - b.rarity || a.level - b.level,
  new: (a, b) => a.order - b.order,
  star: (a, b) => a.star - b.star || a.level - b.level,
  name: (a, b) => b.name.localeCompare(a.name),
}

export function sortEntries(entries: DockEntry[], sort: Sort, ascending: boolean): DockEntry[] {
  const by = compare[sort]
  return entries.sort((a, b) => {
    const owned = Number(!!b.ship) - Number(!!a.ship)
    if (owned) return owned
    const order = by(a, b)
    return (ascending ? order : -order) || a.order - b.order
  })
}

export function ownedEntry(ship: DockShip): DockEntry {
  return {
    key: `s${ship.id}`,
    ship,
    group: Math.floor(ship.template_id / 10),
    name: ship.name,
    rarity: ship.rarity,
    hull: hull(ship.type),
    faction: faction(ship.nation),
    level: ship.level,
    star: ship.star,
    icon: ship.icon,
    order: ship.id,
  }
}

export function catalogEntry(ship: CatalogShip): DockEntry {
  return {
    key: `c${ship.id}`,
    catalog: ship,
    group: ship.group,
    name: clean(ship.name),
    rarity: ship.rarity,
    hull: hull(ship.type_name),
    faction: faction(ship.nation),
    level: 0,
    star: 0,
    icon: ship.icon?.replace(/^squareicon\//, 'shipyardicon/'),
    order: -ship.id,
  }
}
