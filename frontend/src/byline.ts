/** The site title's byline: "爪乇丂卂爪乇丂丂" ("mesamess" in look-alike characters), or plain "mesamess" where
 *  this device has no font for those characters. Used by the desktop and phone headers. */
export const BYLINE = '\u722A\u4E47\u4E02\u5342\u722A\u4E47\u4E02\u4E02'   // 爪乇丂卂爪乇丂丂 ("mesamess" in look-alike characters)

/** True when this device has a font for every character of `text`: each one must draw differently from a
 *  character no font has (which shows as the same empty box / nothing). */
function canDraw(text: string): boolean {
  try {
    const c = document.createElement('canvas'); c.width = c.height = 24
    const g = c.getContext('2d'); if (!g) return true
    g.font = '20px monospace'; g.textBaseline = 'top'
    const draw = (ch: string) => { g.clearRect(0, 0, 24, 24); g.fillText(ch, 2, 2); return c.toDataURL() }
    const missing = draw('\uFFFF')
    return [...new Set(text)].every(ch => draw(ch) !== missing)
  } catch { return true }
}

let cached: string | null = null
export const byline = (): string => (cached ??= canDraw(BYLINE) ? BYLINE : 'mesamess')
