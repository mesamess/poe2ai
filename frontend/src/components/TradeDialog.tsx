import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { api, type CurrencyMap, type Json, type Opportunity, type TradeDraft } from '../api'
import { compact, fmt, hm, name, pct } from '../format'
import { useEscape } from '../useData'
import { STATIC } from '../staticApi'
import { saveTradeNow } from '../localJournal'
import { CurName, ErrorBox, Icon, Ratio, RouteView } from './ui'

type Step = {
  give_currency: string; give_qty: string; get_currency: string; get_qty: string
  plan_give?: number; plan_get?: number; plan_rate?: number; market_rate?: number
}

/** Parse text copied from an item in game (Ctrl+C): name + "Stack Size: 1,234/5,000". */
export function parseItemText(text: string): { qty: number; itemName: string | null } | null {
  const m = text.match(/Stack Size:\s*([\d.,\s]+?)\s*\/\s*[\d.,\s]+/i)
  if (!m) return null
  const qty = Number(m[1].replace(/[.,\s]/g, ''))
  const lines = text.split(/\r?\n/).map(l => l.trim())
  const r = lines.findIndex(l => /^Rarity:/i.test(l))
  return Number.isFinite(qty) ? { qty, itemName: r >= 0 ? lines[r + 1] ?? null : null } : null
}

const toLocalInput = (unix?: number | null) => {
  if (!unix) return ''
  const d = new Date(unix * 1000)
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16)
}
const fromLocalInput = (v: string) => (v ? new Date(v).getTime() / 1000 : null)
const num = (s: string) => (s.trim() === '' ? null : Number(s.replace(',', '.')))

function stepsFrom(draft: TradeDraft, opp?: Opportunity): Step[] {
  if (draft.trade?.legs?.length) {
    return draft.trade.legs.map((l: Json) => ({
      give_currency: l.give_currency, get_currency: l.get_currency,
      give_qty: l.give_qty != null ? String(l.give_qty) : '', get_qty: l.get_qty != null ? String(l.get_qty) : '',
      plan_get: l.expected_get_qty ?? undefined, plan_rate: l.model_rate ?? undefined, market_rate: l.market_rate ?? undefined,
    }))
  }
  if (opp?.legs?.length) {
    return opp.legs.map(l => ({ give_currency: l.frm, get_currency: l.to, give_qty: '', get_qty: '',
      plan_give: l.q_spent, plan_get: l.q_out, plan_rate: l.r_eff, market_rate: l.vwap }))
  }
  if (opp) return opp.route.slice(0, -1).map((c, i) => ({ give_currency: c, get_currency: opp.route[i + 1], give_qty: '', get_qty: '' }))
  return [{ give_currency: 'divine', get_currency: '', give_qty: '', get_qty: '' }]
}

export function TradeDialog({ draft, currencies, onClose, onSaved }:
  { draft: TradeDraft; currencies: CurrencyMap; onClose: () => void; onSaved: () => void }) {
  const [opp, setOpp] = useState<Opportunity | undefined>(draft.opp)
  const [extraCur, setExtraCur] = useState<CurrencyMap>(draft.cur ?? {})
  const cur = useMemo(() => ({ ...currencies, ...extraCur }), [currencies, extraCur])
  const [steps, setSteps] = useState<Step[]>(() => stepsFrom(draft, draft.opp))
  const t = draft.trade
  const [started, setStarted] = useState(toLocalInput(t?.started_at ? Date.parse(t.started_at) / 1000 : null))
  const [finished, setFinished] = useState(toLocalInput(t?.finished_at ? Date.parse(t.finished_at) / 1000 : null))
  const [notes, setNotes] = useState<string>(t?.notes ?? '')
  const [game, setGame] = useState<Json>(null)
  const [err, setErr] = useState<string | null>(null)
  const [pasteNote, setPasteNote] = useState<string | null>(null)
  const [saving, setSaving] = useState(false)
  const [editSteps, setEditSteps] = useState(false)          // unlock currencies / add or remove steps of a saved trade
  const [check, setCheck] = useState<Json>(null)                 // repeat: latest-snapshot re-pricing of the route
  const oppKey = t?.opportunity_key ?? draft.oppKey ?? draft.opp?.key ?? (draft.repeat ? draft.repeat.route.join('>') : undefined)

  // Legs (the plan) only come with the detail endpoint
  useEffect(() => {
    if (t || !oppKey || opp?.legs?.length || draft.repeat) return
    api.get(`/api/opportunities/detail?key=${encodeURIComponent(oppKey)}`).then(d => {
      setOpp(d.opportunity); setExtraCur(c => ({ ...d.currencies, ...c })); setSteps(stepsFrom({}, d.opportunity))
    }).catch(() => {})
  }, [oppKey]) // eslint-disable-line react-hooks/exhaustive-deps
  // Repeat a past route: re-price it on the latest hour even if the scan no longer lists it
  useEffect(() => {
    const rep = draft.repeat
    if (t || !rep) return
    const fallback = { route: rep.route } as Opportunity
    const lastHints = (ss: Step[]) => ss.map((s, i) => ({ ...s, plan_give: rep.last?.[i]?.give ?? undefined, plan_get: rep.last?.[i]?.get ?? undefined }))
    setOpp(fallback); setSteps(lastHints(stepsFrom({}, fallback)))
    const q = `route=${encodeURIComponent(rep.route.join('>'))}${rep.units ? `&units=${rep.units}` : ''}`
    api.get(`/api/route/check?${q}`).then(d => {
      setCheck(d); setExtraCur(c => ({ ...d.currencies, ...c }))
      if (!d.ok) return
      const o = { ...d.opportunity, legs: d.at_size?.completed ? d.at_size.legs : d.opportunity.legs } as Opportunity
      setOpp(o); setSteps(stepsFrom({}, o))
    }).catch(e => setCheck({ ok: false, reason: (e as Error).message }))
  }, []) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { if (!STATIC) api.get('/api/game/status').then(setGame).catch(() => {}) }, [])
  useEffect(() => {          // default times: game-log burst if there is one, else "just now"
    if (t || started) return
    const sug = game?.suggestion
    if (sug && Date.now() / 1000 - sug.finished_at_unix < 3 * 3600) {
      setStarted(toLocalInput(sug.started_at_unix)); setFinished(toLocalInput(sug.finished_at_unix))
    }
  }, [game]) // eslint-disable-line react-hooks/exhaustive-deps

  const nameToId = useMemo(() => {
    const m: Record<string, string> = {}
    for (const [id, c] of Object.entries(cur)) m[c.name.toLowerCase()] = id
    return m
  }, [cur])

  const setStep = (i: number, patch: Partial<Step>) => setSteps(ss => ss.map((s, j) => {
    if (j === i) return { ...s, ...patch }
    if (j === i + 1 && patch.get_currency !== undefined) return { ...s, give_currency: patch.get_currency }   // keep the chain intact
    return s
  }))
  const onPaste = (i: number, field: 'give' | 'get') => (e: React.ClipboardEvent<HTMLInputElement>) => {
    const parsed = parseItemText(e.clipboardData.getData('text'))
    if (!parsed) return
    e.preventDefault()
    const patch: Partial<Step> = { [`${field}_qty`]: String(parsed.qty) }
    const id = parsed.itemName ? nameToId[parsed.itemName.toLowerCase()] : undefined
    const expected = steps[i][`${field}_currency`]
    if (id && expected && id !== expected) setPasteNote(`Pasted ${parsed.itemName}, but this step expects ${name(cur, expected)}. Check the quantity.`)
    else if (id && !expected) Object.assign(patch, { [`${field}_currency`]: id })
    else setPasteNote(`Filled ${parsed.qty} from pasted item text${parsed.itemName ? ` (${parsed.itemName})` : ''}.`)
    setStep(i, patch)
  }

  const start = steps[0]?.give_currency
  const amountIn = num(steps[0]?.give_qty ?? '')
  const last = steps[steps.length - 1]
  const amountOut = last && last.get_currency === start ? num(last.get_qty) : null
  const leftovers = steps.slice(0, -1).map((s, i) => {
    const got = num(s.get_qty), spent = num(steps[i + 1].give_qty)
    return got != null && spent != null && got !== spent ? { currency: s.get_currency, qty: got - spent } : null
  }).filter(Boolean) as { currency: string; qty: number }[]
  const allDone = steps.every(s => num(s.give_qty) && num(s.get_qty) != null) && steps.every(s => s.get_currency)
  const profit = amountIn && amountOut != null ? amountOut - amountIn : null
  // plan totals follow the hints shown (for a repeat that's your last size, not the suggested size)
  const planIn = steps[0]?.plan_give ?? opp?.invested_units, planOut = steps[steps.length - 1]?.plan_get ?? opp?.expected_return_units

  type Status = 'draft' | 'open' | 'closed'
  // with the steps unlocked the route is whatever the steps now say; a changed route no longer matches its opportunity
  const stepRoute = steps.length ? [...steps.map(s => s.give_currency), steps[steps.length - 1].get_currency] : null
  const planned = opp?.route ?? t?.route ?? null
  const routeNow = editSteps ? stepRoute : planned
  const routeChanged = editSteps && JSON.stringify(stepRoute) !== JSON.stringify(planned)
  const body = (status: Status) => ({
    status, opportunity_key: routeChanged ? null : oppKey ?? null, route: routeNow, notes: notes || null,
    description: t?.description ?? null,
    started_at: fromLocalInput(started), finished_at: status === 'closed' ? (fromLocalInput(finished) ?? Date.now() / 1000) : null,
    legs: steps.map(s => ({ give_currency: s.give_currency, get_currency: s.get_currency,
      give_qty: num(s.give_qty), get_qty: num(s.get_qty), expected_get_qty: s.plan_get ?? null })),
  })

  // ---- drafts: a new trade (or one that is already a draft) is autosaved while you type, and again when the
  // window is closed, the app tab changes or the page is left, so nothing typed is lost. Drafts are kept apart
  // from real trades (no statistics) until saved as "in progress" or "finished".
  const draftable = !t || t.status === 'draft'
  const draftId = useRef<number | null>(t?.status === 'draft' ? t.id : null)
  const done = useRef(false)                        // saved properly or discarded: stop autosaving
  const chain = useRef<Promise<unknown>>(Promise.resolve())
  const [draftState, setDraftState] = useState<'' | 'saving' | 'saved' | 'error'>(t?.status === 'draft' ? 'saved' : '')
  const hasContent = steps.some(s => s.give_qty.trim() || s.get_qty.trim()) || notes.trim() !== ''
  const dirty = useRef(false)
  const latest = useRef({ body: body('draft'), hasContent })
  latest.current = { body: body('draft'), hasContent }

  const saveDraft = useCallback(() => {
    chain.current = chain.current.then(async () => {
      if (done.current || !draftable || !latest.current.hasContent || !dirty.current) return
      dirty.current = false
      setDraftState('saving')
      try {
        if (draftId.current) await api.put(`/api/trades/${draftId.current}`, latest.current.body)
        else draftId.current = (await api.post<Json>('/api/trades', latest.current.body)).id
        setDraftState('saved')
      } catch { dirty.current = true; setDraftState('error') }
    })
    return chain.current
  }, [draftable])

  const first = useRef(true)
  useEffect(() => {                                  // debounce: save 1 s after the last change
    if (first.current) { first.current = false; return }
    if (!draftable) return
    dirty.current = true
    const timer = setTimeout(saveDraft, 1000)
    return () => clearTimeout(timer)
  }, [steps, notes, started, finished]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {                                  // leaving or reloading the page: last-chance save
    const flush = () => {
      if (done.current || !draftable || !dirty.current || !latest.current.hasContent) return
      const id = draftId.current
      if (STATIC) {                                  // hosted page: the journal is in this browser, save synchronously
        try { const r = saveTradeNow(latest.current.body, id ?? undefined); draftId.current = r.id } catch { /* storage full */ }
      } else fetch(id ? `/api/trades/${id}` : '/api/trades', { method: id ? 'PUT' : 'POST', keepalive: true,
        headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(latest.current.body) }).catch(() => {})
      dirty.current = false
    }
    window.addEventListener('pagehide', flush)
    return () => { window.removeEventListener('pagehide', flush); flush() }   // unmount (e.g. the app tab changed)
  }, [draftable])

  const close = useCallback(async () => {
    if (draftable && !done.current) {
      await saveDraft()
      if (draftId.current) onSaved()                 // refresh the journal so the draft shows up
    }
    done.current = true
    onClose()
  }, [draftable, saveDraft, onSaved, onClose])
  useEscape(close)

  const discard = async () => {
    if (!confirm('Discard this draft? What you typed will be deleted.')) return
    done.current = true
    await chain.current
    if (draftId.current) { await api.del(`/api/trades/${draftId.current}`).catch(() => {}); onSaved() }
    onClose()
  }

  const save = async (status: 'open' | 'closed') => {
    setSaving(true); setErr(null)
    done.current = true                              // no autosave may overwrite the final save
    await chain.current
    const id = t?.id ?? draftId.current
    try {
      if (id) await api.put(`/api/trades/${id}`, body(status)); else await api.post('/api/trades', body(status))
      onSaved(); onClose()
    } catch (e) { done.current = false; setErr((e as Error).message) } finally { setSaving(false) }
  }

  const route = editSteps ? stepRoute : opp?.route ?? t?.route
  const freeForm = !(opp?.route ?? t?.route) || editSteps
  const editing = !!t && t.status === 'open' && draft.edit
  const sug = game?.suggestion
  return (
    <div className="modal-back" onClick={close}>
      <div className="modal" onClick={e => e.stopPropagation()}>
        <header className="drawer-h"><h2>{t ? (t.status === 'open' ? (editing ? 'Edit trade in progress' : 'Finish trade') : t.status === 'draft' ? 'Continue draft' : 'Edit trade') : 'Log a trade'}</h2><button onClick={close}>✕</button></header>
        {route && <div className="pad-b row gap"><RouteView cur={cur} route={route.filter(Boolean)} />
          {t && !editSteps && <button className="link" onClick={() => setEditSteps(true)}
            title="Change currencies, or add / remove steps (e.g. you went a different way than planned)">change steps</button>}</div>}
        {draft.repeat && !t && <RepeatCheck check={check} cur={cur} past={!!draft.repeat.last?.length} />}
        <p className="muted small">Type what you actually gave and received at each step. Grey numbers are the tool's plan
          {planIn ? ` (${fmt(planIn, 0)} ${name(cur, start)} in → ${fmt(planOut, 1)} out)` : ''}; they are hints, not values.
          Tip: Ctrl+C a currency stack in game and paste it into a quantity box.</p>
        <table className="grid compact trade-steps">
          <thead><tr><th>#</th><th>Gave</th><th>Received</th><th className="r">Your rate</th><th className="r">Plan rate</th><th className="r">vs plan</th><th></th></tr></thead>
          <tbody>{steps.map((s, i) => {
            const g = num(s.give_qty), r = num(s.get_qty)
            const rate = g && r != null ? r / g : null
            return (
              <tr key={i}>
                <td>{i + 1}</td>
                <td><div className="qty">
                  <input inputMode="decimal" value={s.give_qty} placeholder={s.plan_give != null ? fmt(s.plan_give, 0) : 'qty'}
                    onChange={e => setStep(i, { give_qty: e.target.value })} onPaste={onPaste(i, 'give')} size={8} />
                  {freeForm && i === 0 ? <CurrencyInput cur={cur} value={s.give_currency} onChange={v => setStep(i, { give_currency: v })} />
                    : <CurName cur={cur} id={s.give_currency} />}
                </div></td>
                <td><div className="qty">
                  <input inputMode="decimal" value={s.get_qty} placeholder={s.plan_get != null ? fmt(s.plan_get, 0) : 'qty'}
                    onChange={e => setStep(i, { get_qty: e.target.value })} onPaste={onPaste(i, 'get')} size={8} />
                  {freeForm ? <CurrencyInput cur={cur} value={s.get_currency} onChange={v => setStep(i, { get_currency: v })} />
                    : <CurName cur={cur} id={s.get_currency} />}
                </div></td>
                <td className="r">{rate != null ? <Ratio cur={cur} frm={s.give_currency} to={s.get_currency} rate={rate} /> : ''}</td>
                <td className="r muted">{s.plan_rate ? <Ratio cur={cur} frm={s.give_currency} to={s.get_currency} rate={s.plan_rate} /> : ''}</td>
                <td className={`r ${rate && s.plan_rate ? (rate >= s.plan_rate ? 'good' : 'bad') : ''}`}>{rate && s.plan_rate ? pct(rate / s.plan_rate - 1, 1) : ''}</td>
                <td>{freeForm && steps.length > 1 && i === steps.length - 1 &&
                  <button className="link" onClick={() => setSteps(ss => ss.slice(0, -1))}>remove</button>}</td>
              </tr>)
          })}</tbody>
        </table>
        {freeForm && <button className="link" onClick={() => setSteps(ss => [...ss, { give_currency: ss[ss.length - 1].get_currency, get_currency: '', give_qty: '', get_qty: '' }])}>+ add step</button>}
        {pasteNote && <p className="small muted">{pasteNote}</p>}

        <div className="trade-sum">
          <div><span className="muted">In</span> <b>{amountIn != null ? fmt(amountIn, 2) : '—'}</b> {name(cur, start)}</div>
          <div><span className="muted">Out</span> <b>{amountOut != null ? fmt(amountOut, 2) : '—'}</b> {amountOut != null && name(cur, start)}</div>
          <div><span className="muted">Profit</span> <b className={profit != null ? (profit >= 0 ? 'good' : 'bad') : ''}>{profit != null ? `${fmt(profit, 2)} (${pct(profit / amountIn!, 2)})` : '—'}</b></div>
          {leftovers.length > 0 && <div><span className="muted">Left over</span> {leftovers.map(l => `${fmt(l.qty, 0)} ${name(cur, l.currency)}`).join(', ')}
            <span className="muted small"> (valued at market, added to profit on save)</span></div>}
        </div>

        <div className="filters">
          <label>Started <input type="datetime-local" value={started} onChange={e => setStarted(e.target.value)} /></label>
          <label>Finished <input type="datetime-local" value={finished} onChange={e => setFinished(e.target.value)} /></label>
          {sug && <button className="link" title="From the exchange NPC's lines in Client.txt"
            onClick={() => { setStarted(toLocalInput(sug.started_at_unix)); setFinished(toLocalInput(sug.finished_at_unix)) }}>
            use game log: {hm(sug.started_at)}–{hm(sug.finished_at)} ({sug.n_posted} posted, {sug.n_filled} filled)</button>}
          {game && !game.found && <span className="muted small">game log not found</span>}
        </div>
        <textarea placeholder="notes (optional)" value={notes} onChange={e => setNotes(e.target.value)} rows={2} className="notes" />
        <ErrorBox error={err} />
        <div className="row gap end">
          {draftable && <span className="muted small draft-state" title="Closing this window keeps a draft in the Journal; nothing typed is lost">
            {draftState === 'saving' ? 'saving draft…' : draftState === 'saved' ? 'draft saved' : draftState === 'error' ? 'draft not saved (server unreachable)' : hasContent ? '' : 'autosaves as a draft once you type'}</span>}
          {draftable && draftId.current != null && <button className="link" onClick={discard}>discard draft</button>}
          <button onClick={() => save('open')} disabled={saving || !num(steps[0]?.give_qty ?? '')}
            title="Save what you've done so far and finish it later (e.g. an order that hasn't filled yet)">{editing ? 'Save changes' : 'Save as in progress'}</button>
          <button className="primary" onClick={() => save('closed')} disabled={saving || !allDone}>Save finished trade</button>
        </div>
      </div>
    </div>
  )
}

function CurrencyInput({ cur, value, onChange }: { cur: CurrencyMap; value: string; onChange: (id: string) => void }) {
  const [text, setText] = useState(value ? name(cur, value) : '')
  useEffect(() => { setText(value ? name(cur, value) : '') }, [value, cur])
  const options = useMemo(() => Object.entries(cur).sort((a, b) => a[1].name.localeCompare(b[1].name)), [cur])
  return (
    <>
      <input list="currency-options" value={text} placeholder="currency" size={16}
        onChange={e => {
          setText(e.target.value)
          const hit = options.find(([, c]) => c.name.toLowerCase() === e.target.value.toLowerCase())
          if (hit) onChange(hit[0])
        }} />
      <datalist id="currency-options">{options.map(([id, c]) => <option key={id} value={c.name} />)}</datalist>
    </>
  )
}

/** What the latest hour says about a route you're repeating. An estimate from the hourly digest, not a quote. */
function RepeatCheck({ check, cur, past }: { check: Json; cur: CurrencyMap; past: boolean }) {
  const what = past ? 'Repeating a past route' : 'Your custom route'
  if (!check) return <div className="repeat-check muted small">Re-pricing this route on the latest hour…</div>
  if (!check.ok) return <div className="repeat-check warn small">{what}. {check.reason} You can still log it by hand.</div>
  const o = check.opportunity, a = check.at_size
  const line = (p: number, roi: number) => <b className={p > 0 ? 'good' : 'bad'}>{p > 0 ? '+' : ''}{fmt(p, 2)}<Icon cur={cur} id="divine" size={14} /> ({pct(roi, 1)})</b>
  const start = o.route[0]
  const good = (a?.completed ? a.net_profit_div : o.net_profit_div) > 0
  return (
    <div className={`repeat-check small ${good ? '' : 'warn'}`}>
      <div><b>{what}</b> · {check.listed ? 'also in the current list' : 'not in the current list'} · latest-hour estimate, not a guaranteed price</div>
      {a && (a.completed
        ? <div>At your last size ({fmt(a.units, 0)} {name(cur, start)}): {line(a.net_profit_div, a.net_roi)}{a.gold ? ` · ≈${compact(a.gold)} gold` : ''}</div>
        : <div className="bad">At your last size ({fmt(a.units, 0)} {name(cur, start)}) the route can't complete at the latest volumes.</div>)}
      <div>{o.tier === 'theoretical' ? 'No profitable size at the latest rates' : <>Best size {fmt(o.invested_units, 0)} {name(cur, start)}: {line(o.net_profit_div, o.net_roi)}</>}
        {' · '}confidence {fmt(o.confidence, 0)}</div>
      {a?.completed && <div className="muted">Grey hints below are planned for your last size.</div>}
    </div>
  )
}
