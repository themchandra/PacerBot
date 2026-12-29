import { useEffect, useRef, useState } from 'react'

import Perception from './Perception'

function clock(seconds) {
  const value = Math.floor(seconds)
  return Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0')
}
const pace = (speed) => (speed > 0 ? clock(Math.round(3600 / speed)) : '–:––')
const states = {
  idle: 'Idle',
  ready: 'Ready',
  running: 'Running',
  stopped: 'Stopped',
  emergency_stop: 'E-stop latched',
}

async function request(url, options) {
  const res = await fetch(url, {
    ...options,
    signal: AbortSignal.timeout(2200),
  })
  const data = await res.json()
  if (!res.ok)
    throw new Error(
      typeof data.detail === 'string' ? data.detail : 'Request refused',
    )
  return data
}

function Track({ meters, speed }) {
  const progress = ((meters ?? 0) % 400) / 400
  return (
    <div className="track">
      <svg viewBox="0 0 360 206" aria-hidden="true">
        {[7, 15, 23, 31].map((d) => (
          <rect
            key={d}
            x={d}
            y={d}
            width={360 - 2 * d}
            height={206 - 2 * d}
            rx={103 - d}
            fill="none"
            stroke="#3d514f"
            strokeWidth="1.4"
          />
        ))}
        <path d="M180 5v29" stroke="white" strokeWidth="2" />
        <path
          d="M180 19h77a84 84 0 0 1 0 168H103a84 84 0 0 1 0-168Z"
          pathLength="1"
          stroke="#caff64"
          fill="none"
          strokeLinecap="round"
          strokeWidth="7"
          strokeDasharray={progress + ' 1'}
          opacity={meters == null ? 0 : 1}
        />
      </svg>
      <div>
        <span>Current pace</span>
        <strong>{pace(speed)}</strong>min/km
      </div>
    </div>
  )
}

export default function App() {
  const [debug, setDebug] = useState(location.hash === '#perception')
  useEffect(() => {
    const change = () => setDebug(location.hash === '#perception')
    window.addEventListener('hashchange', change)
    return () => window.removeEventListener('hashchange', change)
  }, [])
  const [input, setInput] = useState('6:00')
  const [data, setData] = useState(null)
  const [connection, setConnection] = useState('Connecting')
  const [pending, setPending] = useState('')
  const [message, setMessage] = useState('')
  const generation = useRef(0)
  const lastSample = useRef(null)

  async function refresh() {
    const id = ++generation.current
    try {
      const sample = await request('/api/telemetry')
      if (id !== generation.current) return
      const previous = lastSample.current
      if (!previous || sample.timestamp_ms !== previous.timestamp) {
        lastSample.current = {
          timestamp: sample.timestamp_ms,
          received: Date.now(),
        }
      } else if (Date.now() - previous.received > 2000) {
        setConnection('Stale')
        setData(null)
        return
      }
      setConnection('Connected')
      setData(sample)
    } catch {
      if (id === generation.current) {
        setConnection('Offline')
        setData(null)
      }
    }
  }

  useEffect(() => {
    let timer,
      disposed = false
    async function poll() {
      await refresh()
      if (!disposed) timer = setTimeout(poll, 500)
    }
    poll()
    return () => {
      disposed = true
      clearTimeout(timer)
      generation.current++
    }
  }, [])

  const commandId = useRef(0)
  async function command(action) {
    const set = action === 'pace'
    const [min, sec] = input.split(':').map(Number)
    const seconds = min * 60 + sec
    if (
      set &&
      (!/^\d{1,2}:[0-5]\d$/.test(input) || seconds < 120 || seconds > 3600)
    ) {
      setMessage('Use m:ss between 2:00 and 60:00 per km.')
      return
    }
    const id = ++commandId.current
    setPending(action)
    setMessage('')
    try {
      await request(set ? '/api/pace/set' : '/api/control/' + action, {
        method: 'POST',
        ...(set && {
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ pace_kmh: 3600 / seconds }),
        }),
      })
    } catch (err) {
      if (id === commandId.current) setMessage(err.message)
    } finally {
      await refresh()
      if (id === commandId.current) setPending('')
    }
  }

  const running = data?.state === 'running'
  const locked = data?.state === 'emergency_stop'
  const disabled = !data || locked || !!pending
  return (
    <main className={debug ? 'wide' : ''}>
      <header>
        <h1>
          <svg viewBox="0 0 36 30" aria-hidden="true">
            <path
              d="M2 26L15 4h9a8 8 0 1 1 0 16H15m-3 6 9-15"
              fill="none"
              stroke="currentColor"
              strokeWidth="5"
            />
          </svg>
          PacerBot
        </h1>
        <span className={'link ' + (data ? 'online' : '')} role="status">
          {connection}
        </span>
      </header>
      <div className="mode">
        {data?.mode === 'mock' ? 'Python mock' : 'Simulation'} · No hardware
        control
      </div>
      <nav className="tabs" aria-label="Simulation views">
        <a href="#control" aria-current={!debug ? 'page' : undefined}>
          Control
        </a>
        <a href="#perception" aria-current={debug ? 'page' : undefined}>
          Perception
        </a>
      </nav>
      {debug ? (
        <>
          {running && (
            <div className="sim-active">
              Simulation running · {pace(data.current_speed)} /km{' '}
              <button onClick={() => command('stop')}>Stop run</button>
            </div>
          )}
          <Perception />
        </>
      ) : (
        <>
          <section className="dashboard">
            <div className="row">
              <span>
                {data?.distance_m != null
                  ? 'Lap ' +
                    (1 + Math.floor(data.distance_m / 400)) +
                    ' / 400 m'
                  : 'Session'}
              </span>
              <b className={locked ? 'warning' : ''}>
                {states[data?.state] ?? 'No telemetry'}
              </b>
            </div>
            <Track meters={data?.distance_m} speed={data?.current_speed} />
            <div className="metrics">
              <div>
                Distance
                <strong>
                  {data?.distance_m?.toFixed(1) ?? '–'} <small>m</small>
                </strong>
              </div>
              <div>
                Time
                <strong>
                  {data?.elapsed_s != null ? clock(data.elapsed_s) : '–:––'}
                </strong>
              </div>
              <div>
                Speed
                <strong>
                  {data?.current_speed?.toFixed(1) ?? '–'} <small>km/h</small>
                </strong>
              </div>
            </div>
          </section>
          <section className="panel">
            <div className="row">
              <label htmlFor="pace">Target pace</label>
              <span>Set to {pace(data?.target_speed)} /km</span>
            </div>
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (!disabled) command('pace')
              }}
            >
              <div className="field">
                <input
                  id="pace"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  maxLength={5}
                  placeholder="6:00"
                />
                <span>min/km</span>
              </div>
              <button disabled={disabled}>Set pace</button>
            </form>
            <div className="buttons">
              <button
                className="start"
                disabled={disabled || running || !data.target_speed}
                onClick={() => command('start')}
              >
                ▶　Start
              </button>
              <button
                disabled={disabled || !running}
                onClick={() => command('stop')}
              >
                ■　Stop
              </button>
            </div>
            <button
              className="estop"
              disabled={!data || locked || pending === 'estop'}
              onClick={() => command('estop')}
            >
              Emergency stop
            </button>
            <p role="status">
              {!data
                ? 'Waiting for fresh telemetry…'
                : locked
                  ? 'Stop latched. Restart the simulator to reset.'
                  : message ||
                    (pending
                      ? 'Waiting for confirmation…'
                      : !data.target_speed
                        ? 'Set a pace to enable Start.'
                        : running
                          ? 'Running at target pace.'
                          : 'Start to run at the set pace.')}
            </p>
          </section>
        </>
      )}
    </main>
  )
}
