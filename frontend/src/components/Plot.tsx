import Plotly from 'plotly.js-dist-min'
import { useEffect, useRef } from 'react'

const BASE_LAYOUT = {
  paper_bgcolor: 'rgba(0,0,0,0)', plot_bgcolor: 'rgba(0,0,0,0)',
  font: { color: '#c9d1d9', size: 11, family: 'Inter, system-ui, sans-serif' },
  margin: { l: 50, r: 16, t: 24, b: 36 },
  xaxis: { gridcolor: '#232a33', zerolinecolor: '#2d3640' },
  yaxis: { gridcolor: '#232a33', zerolinecolor: '#2d3640' },
  legend: { orientation: 'h', y: -0.2 },
  hovermode: 'x unified',
}

export function Plot({ data, layout, height = 300, config }: { data: unknown[]; layout?: Record<string, unknown>; height?: number; config?: Record<string, unknown> }) {
  const ref = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    const l = { ...BASE_LAYOUT, ...layout, height,
      xaxis: { ...BASE_LAYOUT.xaxis, ...(layout?.xaxis as object) },
      yaxis: { ...BASE_LAYOUT.yaxis, ...(layout?.yaxis as object) } }
    Plotly.react(el, data, l, { displaylogo: false, responsive: true, modeBarButtonsToRemove: ['lasso2d', 'select2d'], ...config })
  }, [data, layout, height, config])
  useEffect(() => () => { if (ref.current) Plotly.purge(ref.current) }, [])
  return <div ref={ref} style={{ width: '100%', minHeight: height }} />
}
