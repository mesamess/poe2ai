/** Trader level from total realized profit: the Journal's Level panel and the full 100-level ladder. */
import { useEffect, useRef, useState } from 'react'
import type { CurrencyMap } from '../api'
import { LEVEL_NAMES, LEVEL_THRESHOLDS, MAX_LEVEL, levelFor, progressIn } from '../levels'
import { fmt } from '../format'
import { Icon } from './ui'
import { useEscape } from '../useData'

/** Divine amounts at the right precision for a level threshold. */
export const divAmt = (x: number) => (x === 0 ? '0' : Math.abs(x) < 10 ? fmt(x, 1) : fmt(Math.round(x), 0))

/** Level badge tone by band of ten, so the ladder visibly climbs. */
export const band = (level: number) => Math.min(9, Math.floor((level - 1) / 10))

export function LevelBar({ progress, className = '' }: { progress: number; className?: string }) {
  return <div className={`lvl-bar ${className}`} role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(progress * 100)}>
    <div style={{ width: `${Math.max(0, Math.min(1, progress)) * 100}%` }} /></div>
}

/** Every level with its threshold and a bar: full for levels passed, partial for the current one, empty ahead. */
export function LevelLadder({ profit, cur }: { profit: number; cur: CurrencyMap }) {
  const me = levelFor(profit).level
  const list = useRef<HTMLOListElement>(null)
  const mine = useRef<HTMLLIElement>(null)
  // open with your level in the middle of the list (scrolling only the list, not the page or the title)
  useEffect(() => { const l = list.current, m = mine.current; if (l && m) l.scrollTop = m.offsetTop - l.clientHeight / 2 + m.clientHeight / 2 }, [])
  return (
    <ol className="lvl-ladder" ref={list}>
      {LEVEL_NAMES.map((n, i) => {
        const level = i + 1, p = progressIn(level, profit)
        const next = level < MAX_LEVEL ? LEVEL_THRESHOLDS[level] : null
        return (
          <li key={level} ref={level === me ? mine : undefined} className={level < me ? 'done' : level === me ? 'me' : 'ahead'}>
            <span className={`lvl-badge b${band(level)}`}>{level}</span>
            <span className="lvl-row-main">
              <span className="lvl-row-top"><b>{n}</b>
                <span className="muted amt">{divAmt(LEVEL_THRESHOLDS[i])}{next != null && <>–{divAmt(next)}</>}<Icon cur={cur} id="divine" size={14} /></span></span>
              <LevelBar progress={p} />
            </span>
          </li>)
      })}
    </ol>
  )
}

/** Desktop Journal panel: level, name, progress to the next level, and the full ladder on click. */
export function LevelKpi({ profit, cur }: { profit: number; cur: CurrencyMap }) {
  const [open, setOpen] = useState(false)
  const L = levelFor(profit)
  return (
    <>
      <button className="kpi lvl-kpi" onClick={() => setOpen(true)} title="Your level from total realized profit. Click to see all 100 levels.">
        <div className="kpi-l">Level</div>
        <div className="lvl-head"><span className={`lvl-badge big b${band(L.level)}`}>{L.level}</span><span className="lvl-name">{L.name}</span></div>
        <LevelBar progress={L.progress} />
        <div className="kpi-s">{L.next == null ? 'Top level reached: 100,000 Divine Orbs of profit'
          : <span className="amt">{divAmt(L.toNext)}<Icon cur={cur} id="divine" size={14} />&nbsp;to Level {L.level + 1} · {L.nextName}</span>}</div>
      </button>
      {open && <LevelModal profit={profit} cur={cur} onClose={() => setOpen(false)} />}
    </>
  )
}

function LevelModal({ profit, cur, onClose }: { profit: number; cur: CurrencyMap; onClose: () => void }) {
  useEscape(onClose)
  const L = levelFor(profit)
  return (
    <div className="modal-back" onClick={onClose}>
      <div className="modal lvl-modal" onClick={e => e.stopPropagation()}>
        <header className="drawer-h"><h2>Levels</h2><button onClick={onClose}>✕</button></header>
        <p className="muted small">Your level grows with total realized profit from finished trades, from Level 1 up to Level 100 at
          100,000 Divine Orbs. You are <b>Level {L.level} · {L.name}</b> with <span className="amt">{divAmt(profit)}<Icon cur={cur} id="divine" size={14} /></span>.</p>
        <LevelLadder profit={profit} cur={cur} />
      </div>
    </div>
  )
}
