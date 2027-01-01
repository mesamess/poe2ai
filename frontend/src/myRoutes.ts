/**
 * "My routes": custom chains the user saved, kept in this browser (localStorage), on the local app and the
 * hosted page alike. Each is re-priced on the latest hourly data through /api/route/check (on the hosted page
 * that runs routeModel.ts in the browser). Journal backups carry them along.
 */
import { useEffect, useState } from 'react'

const KEY = 'poe2ai.routes.v1'
const EVENT = 'poe2ai-routes'
export type MyRoute = { route: string[]; added_at: number }

/** The prefix detail views use to price a route with /api/route/check instead of the scan's listing. */
export const ROUTE_PREFIX = 'route:'

const keyOf = (route: string[]) => route.join('>')

export function loadRoutes(): MyRoute[] {
  try {
    const v = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(v) ? v.filter(r => Array.isArray(r?.route) && r.route.length >= 3) : []
  } catch { return [] }
}

function store(list: MyRoute[]) {
  localStorage.setItem(KEY, JSON.stringify(list))
  window.dispatchEvent(new Event(EVENT))
}

export const isSaved = (route: string[]) => loadRoutes().some(r => keyOf(r.route) === keyOf(route))

export function saveRoute(route: string[]) {
  if (isSaved(route)) return
  store([{ route, added_at: Date.now() / 1000 }, ...loadRoutes()])
}

export function removeRoute(route: string[]) {
  store(loadRoutes().filter(r => keyOf(r.route) !== keyOf(route)))
}

/** Add routes from a backup; returns how many were new. */
export function mergeRoutes(list: unknown): number {
  if (!Array.isArray(list)) return 0
  const have = new Set(loadRoutes().map(r => keyOf(r.route)))
  const add = list.filter((r): r is MyRoute => Array.isArray(r?.route) && r.route.length >= 3 && r.route.every((c: unknown) => typeof c === 'string')
    && r.route[0] === r.route[r.route.length - 1] && !have.has(keyOf(r.route)))
  if (add.length) store([...loadRoutes(), ...add.map(r => ({ route: r.route, added_at: r.added_at ?? Date.now() / 1000 }))])
  return add.length
}

/** The saved routes, kept in sync across components and browser tabs. */
export function useMyRoutes(): MyRoute[] {
  const [list, setList] = useState(loadRoutes)
  useEffect(() => {
    const on = () => setList(loadRoutes())
    window.addEventListener(EVENT, on)
    window.addEventListener('storage', on)
    return () => { window.removeEventListener(EVENT, on); window.removeEventListener('storage', on) }
  }, [])
  return list
}
