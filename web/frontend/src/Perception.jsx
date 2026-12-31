import { useEffect, useRef, useState } from 'react'
import './Perception.css'

function useJson(url, interval) {
  const [data, setData] = useState(null)
  useEffect(() => {
    let timer
    const abort = new AbortController()
    async function load() {
      try {
        const response = await fetch(url, { signal: abort.signal })
        if (!response.ok) throw Error()
        const value = await response.json()
        if (!abort.signal.aborted) setData(value)
      } catch {
        if (!abort.signal.aborted) setData(false)
      }
      if (interval && !abort.signal.aborted) timer = setTimeout(load, interval)
    }
    load()
    return () => {
      abort.abort()
      clearTimeout(timer)
    }
  }, [url, interval])
  return data
}

const formatTime = (ms) => (ms / 1000).toFixed(2) + ' s'
const percent = (n) => (100 * n).toFixed(1) + '%'
const processing = (r) => r.decode_ms + r.detector_ms + r.geometry_ms
const duration = (n) => (n == null ? '—' : n.toFixed(2) + ' ms')

function Board() {
  const stats = useJson('/api/board', 3000)
  if (stats?.thermal_zone_0_c == null && stats?.used_mib == null) return null
  return (
    <div className="hoststats">
      Live host · {stats.thermal_zone_0_c ?? '—'} °C · {stats.used_mib ?? '—'}{' '}
      MiB RAM used
    </div>
  )
}

function image(url) {
  const img = new Image()
  img.src = url
  return img.decode().then(() => img)
}

// One canvas commit per decoded pair. Never mix measurements from an
// incoming seek with the previous image.
function paint(canvas, original, mask, view, r) {
  const w = (canvas.width = original.naturalWidth),
    h = (canvas.height = original.naturalHeight)
  const ctx = canvas.getContext('2d')
  if (view === 'Mask') {
    ctx.drawImage(mask, 0, 0)
    return
  }
  if (view === 'Overlay') {
    ctx.drawImage(mask, 0, 0)
    const pixels = ctx.getImageData(0, 0, w, h)
    for (let i = 0; i < pixels.data.length; i += 4) {
      pixels.data[i + 3] = pixels.data[i] ? 180 : 0
      pixels.data[i] = 255
      pixels.data[i + 1] = 198
      pixels.data[i + 2] = 42
    }
    ctx.putImageData(pixels, 0, 0)
    ctx.globalCompositeOperation = 'destination-over'
  }
  ctx.drawImage(original, 0, 0)
  if (view !== 'Overlay') return
  ctx.globalCompositeOperation = 'source-over'
  ctx.strokeStyle = '#ffffffcc'
  ctx.lineWidth = 2
  ctx.setLineDash([6, 7])
  ctx.beginPath()
  ctx.moveTo(w / 2, 0)
  ctx.lineTo(w / 2, h)
  ctx.stroke()
  if (r.offset == null) return
  ctx.setLineDash([])
  ctx.lineWidth = 3
  ctx.strokeStyle = '#caff64'
  ctx.beginPath()
  ctx.moveTo(r.left, r.y)
  ctx.lineTo(r.right, r.y)
  ctx.stroke()
  ctx.fillStyle = '#caff64'
  ctx.beginPath()
  ctx.arc((r.left + r.right) / 2, r.y, 6, 0, Math.PI * 2)
  ctx.fill()
}

function Player({ clip, method, host }) {
  const base = '/replays/' + clip.id + '/'
  const data = useJson(base + 'data.json')
  const [view, setView] = useState('Overlay')
  const [pos, setPos] = useState(0)
  const [display, setDisplay] = useState(null)
  const shown = display?.method === method && display.view === view ? display.pos : null
  const deadline = useRef(0)
  const [playing, setPlaying] = useState(false)
  const [rate, setRate] = useState(1)
  const [failed, setFailed] = useState(false)
  const canvas = useRef()
  const rows = data?.series?.[method],
    times = data?.times
  const last = clip.count - 1
  const r = rows?.[shown]
  function seek(n) {
    setPlaying(false)
    setPos(n)
  }
  useEffect(() => {
    if (!rows) return
    let current = true
    setFailed(false)
    Promise.all([
      image(base + pos + '.jpg'),
      view === 'Original' ? null : image(base + method + '-' + pos + '.png'),
    ])
      .then(([original, mask]) => {
        if (!current) return
        paint(canvas.current, original, mask, view, rows[pos])
        setDisplay({ pos, method, view })
        if (pos < last) {
          image(base + (pos + 1) + '.jpg').catch(() => {})
          if (view !== 'Original')
            image(base + method + '-' + (pos + 1) + '.png').catch(() => {})
        }
      })
      .catch(() => {
        if (current) {
          setFailed(true)
          setPlaying(false)
          setDisplay(null)
        }
      })
    return () => {
      current = false
    }
  }, [rows, pos, view, base, method, last])
  useEffect(() => {
    if (!playing || shown !== pos || !times) return
    if (pos === last) {
      setPlaying(false)
      return
    }
    const now = performance.now()
    const due = Math.max(
      now,
      deadline.current + (times[pos + 1] - times[pos]) / rate,
    )
    const timer = setTimeout(() => {
      deadline.current = due
      setPos(pos + 1)
    }, due - now)
    return () => clearTimeout(timer)
  }, [pos, shown, playing, times, rate, last])
  if (!rows)
    return (
      <p>
        {data === false ? 'Recording data unavailable.' : 'Loading recording…'}
      </p>
    )
  const pairs = rows.filter((f) => f.offset != null).length
  const next = rows.findIndex((f, i) => i > pos && f.offset != null)
  const fps =
    (1000 * rows.length) / rows.reduce((total, f) => total + processing(f), 0)
  return (
    <div className="analysis">
      <section className="viewer">
        <div className="viewbuttons">
          {['Original', 'Overlay', 'Mask'].map((v) => (
            <button
              key={v}
              aria-pressed={view === v}
              onClick={() => setView(v)}
            >
              {v}
            </button>
          ))}
        </div>
        <div className="screen">
          <canvas ref={canvas} aria-label="Recorded track frame" hidden={!r} />
          {failed && (
            <p role="alert">
              {view === 'Original'
                ? 'Frame unavailable. Seek to another frame.'
                : 'Frame or mask unavailable. Try Original or another frame.'}
            </p>
          )}
        </div>
        <div className="caption">
          {view === 'Overlay'
            ? 'Gold · paint candidates　 Lime · fitted pair'
            : view === 'Mask'
              ? 'White · paint candidates'
              : 'Recorded frame'}
          <span>{shown != null ? formatTime(times[shown]) : '—'}</span>
        </div>
        <div className="ribbon" aria-hidden="true">
          {rows.map((f, i) => (
            <i key={i} className={f.offset != null ? 'fit' : ''} />
          ))}
        </div>
        <input
          type="range"
          aria-label="Frame"
          value={pos}
          min="0"
          max={last}
          onChange={(e) => seek(+e.target.value)}
        />
        <div className="transport">
          <button
            aria-label="Previous frame"
            disabled={!pos}
            onClick={() => seek(pos - 1)}
          >
            ◀
          </button>
          <button
            className="play"
            disabled={failed}
            onClick={() => {
              deadline.current = performance.now()
              if (pos === last) setPos(0)
              setPlaying(!playing)
            }}
          >
            {playing ? 'Pause' : pos === last ? 'Replay' : 'Play'}
          </button>
          <button
            aria-label="Next frame"
            disabled={pos === last}
            onClick={() => seek(pos + 1)}
          >
            ▶
          </button>
          <select
            aria-label="Playback speed"
            value={rate}
            onChange={(e) => {
              deadline.current = performance.now()
              setRate(+e.target.value)
            }}
          >
            {[0.25, 0.5, 1].map((n) => (
              <option key={n} value={n}>
                {n}×
              </option>
            ))}
          </select>
        </div>
        <div className="caption">
          <span>
            Frame {shown != null ? shown + 1 : '—'} / {clip.count}
          </span>
          <button disabled={next < 0} onClick={() => seek(next)}>
            Next fit →
          </button>
        </div>
      </section>
      <div className="diagnostics">
        <section>
          <div className="row">
            <h3>Lane geometry</h3>
            <b className="badge">
              {r?.offset == null
                ? 'No fit'
                : r.confidence < 0.25
                  ? 'Weak fit'
                  : 'Candidate fit'}
            </b>
          </div>
          <dl>
            <dt>Center offset</dt>
            <dd>
              {r?.offset == null
                ? '—'
                : (r.offset > 0 ? '+' : '') + r.offset.toFixed(3)}
            </dd>
            <dt>Image heading</dt>
            <dd>
              {r?.heading_rad == null
                ? '—'
                : ((r.heading_rad * 180) / Math.PI).toFixed(1) + '°'}
            </dd>
            <dt>Fit confidence</dt>
            <dd>{r?.offset == null ? '—' : percent(r.confidence)}</dd>
            <dt>Mask coverage</dt>
            <dd>{r ? percent(r.coverage) : '—'}</dd>
          </dl>
          <div className="note">
            {pairs} of {rows.length} frames have a fit (lime bars).{' '}
            {r?.offset == null
              ? 'No lane pair for this frame.'
              : 'Positive offset means right of image center.'}{' '}
            Fits can include glare and shadows.
          </div>
        </section>
        <section>
          <h3>Recorded processing</h3>
          <dl>
            <dt>Clip throughput</dt>
            <dd>{fps.toFixed(1)} fps</dd>
            <dt>Decode</dt>
            <dd>{duration(r?.decode_ms)}</dd>
            <dt>Detector</dt>
            <dd>{duration(r?.detector_ms)}</dd>
            <dt>ONNX inference</dt>
            <dd>
              {method === 'onnx' ? duration(r?.inference_ms) : 'Not used'}
            </dd>
            <dt>Geometry</dt>
            <dd>{duration(r?.geometry_ms)}</dd>
            <dt>Frame total</dt>
            <dd>{duration(r && processing(r))}</dd>
          </dl>
          <div className="note">
            {host} · Excludes export and playback. Confidence measures geometric
            consistency.
          </div>
        </section>
      </div>
    </div>
  )
}

export default function Perception() {
  const index = useJson('/replays/index.json')
  const [selected, setSelected] = useState('')
  const [method, setMethod] = useState('contrast')
  if (!index)
    return (
      <p>
        {index === false
          ? 'No replays available. Run web/prepare_replay.py and restart the simulator.'
          : 'Loading clips…'}
      </p>
    )
  const clip = index.clips.find((c) => c.id === selected) ?? index.clips[0]
  return (
    <div className="replay">
      <div className="title">
        <h2>Track replay</h2>
        <Board />
      </div>
      <div className="note">
        Recorded video only · Playback is independent of the simulated run.
      </div>
      <div className="selectors">
        <label>
          Recording
          <select value={clip.id} onChange={(e) => setSelected(e.target.value)}>
            {index.clips.map((c) => (
              <option key={c.id} value={c.id}>
                {c.file}
              </option>
            ))}
          </select>
        </label>
        <label>
          Detector
          <select value={method} onChange={(e) => setMethod(e.target.value)}>
            {Object.entries(index.methods).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
      <Player key={clip.id} clip={clip} method={method} host={index.host} />
      <a
        className="download"
        href={'/replays/' + clip.id + '/frames.csv'}
        download={clip.id + '.csv'}
      >
        Download frame metrics ↓
      </a>
    </div>
  )
}
