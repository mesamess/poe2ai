/** Trader levels from total realized profit: Level 1 at nothing, Level 100 at 100,000 Divine Orbs.
 *  The steps grow along a cubic curve (early levels come quickly, late ones take real volume), rounded to tidy numbers. */

export const MAX_LEVEL = 100
export const TOP_PROFIT_DIV = 100_000

export const LEVEL_NAMES: readonly string[] = [
  'Crook', 'Pickpocket', 'Coin Sniffer', 'Penny Pincher', 'Loose Change Collector',
  'Couch Cushion Miner', 'Piggy Bank Breaker', 'Pocket Lint Investor', 'Street Hustler', 'Bargain Hunter',
  'Haggler', 'Flea Market Mogul', 'Pawn Shop Regular', 'Coupon Clipper', 'Sidewalk Trader',
  'Barter Apprentice', 'Junk Dealer', 'Scrap Merchant', 'Market Stall Keeper', 'Peddler',
  'Moneychanger', 'Tip Jar Tycoon', 'Petty Cashier', 'Lemonade Stand CEO', 'Small-Time Speculator',
  'Arbitrage Intern', 'Spreadsheet Squire', 'Ledger Scribbler', 'Bookkeeper', 'Uncertified Accountant',
  'Margin Nibbler', 'Spread Sniper', 'Dip Buyer', 'Chart Astrologer', 'Candle Reader',
  'Paper Hands', 'Diamond Hands', 'Bull in Training', 'Bear Whisperer', 'Day Trader',
  'Swing Trader', 'Order Book Lurker', 'Liquidity Provider', 'Slippage Survivor', 'Market Maker',
  'Compound Interest Enjoyer', 'Dividend Collector', 'Portfolio Juggler', 'Hedge Hog', 'Fund Manager',
  'Stockbroker', 'Wolf of Trade Street', 'Loan Shark', 'Venture Vulture', 'Angel Investor',
  'Private Equity Goblin', 'Hedge Fund Hotshot', 'Tax Loophole Explorer', 'Offshore Accountant', 'Shell Company Architect',
  'Corner Office Dweller', 'Golden Parachutist', 'Bonus Season Enjoyer', 'Merchant Prince', 'Guild Treasurer',
  'Banker', 'Bank Manager', 'Central Banker', 'Money Printer (Go Brrr)', 'Interest Rate Setter',
  'Bond Baron', 'Commodity King', 'Trade Route Tsar', 'Shipping Magnate', 'Railroad Tycoon',
  'Oil Baron', 'Industrialist', 'Robber Baron', 'Monopolist', 'Cartel Boss',
  'Market Manipulator', 'Whale', 'Leviathan of Liquidity', 'Millionaire', 'Multimillionaire',
  'Billionaire', 'Yacht Collector', 'Island Owner', 'Private Space Program', 'Oligarch',
  'Kingmaker', 'Dragon on a Gold Hoard', 'Treasury of the Realm', 'Keeper of the Mint', 'Master of Coin',
  'Economic Superpower', 'Walking GDP', 'Living Stock Index', 'Inflation Itself', 'Owner of the Economy',
]

/** Round so thresholds read cleanly: one decimal below 10, two significant figures below 1,000, three above. */
function tidy(x: number): number {
  if (x < 10) return Math.round(x * 10) / 10
  const p = 10 ** (Math.floor(Math.log10(x)) - (x < 1000 ? 1 : 2))
  return Math.round(x / p) * p
}

/** Total realized profit (Divine) needed to reach each level; index 0 is Level 1 (0), index 99 is Level 100. */
export const LEVEL_THRESHOLDS: readonly number[] = Array.from({ length: MAX_LEVEL }, (_, i) =>
  i === MAX_LEVEL - 1 ? TOP_PROFIT_DIV : tidy(TOP_PROFIT_DIV * (i / (MAX_LEVEL - 1)) ** 3))

export interface LevelInfo {
  level: number            // 1..100
  name: string
  floor: number            // profit where this level starts
  next: number | null      // profit where the next level starts (null at Level 100)
  nextName: string | null
  progress: number         // 0..1 through this level
  toNext: number           // Divine still needed for the next level
}

export function levelFor(profitDiv: number): LevelInfo {
  const p = Number.isFinite(profitDiv) ? profitDiv : 0
  let i = 0
  while (i + 1 < MAX_LEVEL && p >= LEVEL_THRESHOLDS[i + 1]) i++
  const floor = LEVEL_THRESHOLDS[i]
  const next = i + 1 < MAX_LEVEL ? LEVEL_THRESHOLDS[i + 1] : null
  return {
    level: i + 1, name: LEVEL_NAMES[i], floor, next, nextName: next == null ? null : LEVEL_NAMES[i + 1],
    progress: next == null ? 1 : Math.min(1, Math.max(0, (p - floor) / (next - floor))),
    toNext: next == null ? 0 : Math.max(0, next - p),
  }
}

/** How far through a given level (1..100) a profit is: 1 for levels passed, 0 for ones not reached. */
export function progressIn(level: number, profitDiv: number): number {
  const floor = LEVEL_THRESHOLDS[level - 1]
  const next = level < MAX_LEVEL ? LEVEL_THRESHOLDS[level] : null
  if (next == null) return profitDiv >= floor ? 1 : 0
  return Math.min(1, Math.max(0, (profitDiv - floor) / (next - floor)))
}
