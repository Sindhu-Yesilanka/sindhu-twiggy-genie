import { useState, useMemo, useEffect, useRef, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import {
  MapPin,
  ReceiptText,
  ShoppingBag,
  UserRound,
  X,
  ArrowUp,
  Sparkles,
  Plus,
  LogOut,
  Check,
  LoaderCircle,
} from 'lucide-react'
import '@fontsource-variable/dm-sans'
import './style.css'
import { Account, Brand, Preferences, preferences } from './Account'
import { Facts, Approval, Basket, Choices, History } from './Commerce'
import {
  client,
  problem,
  readable,
  recovery,
  type Preview,
  type Profile,
  type Cart,
  type Results,
  type Dish,
  type Order,
} from './api'

type Trace = { name: string; label: string; ok?: boolean; latency_ms?: number }
interface Turn {
  request: string
  text: string
  tools: Trace[]
  results: Results[]
  profile: Profile
  cart: Cart
  order?: Order
}
type Panel = 'Profile' | 'Cart' | 'Orders'
function Modal({ title, close, children, home }: { home: () => void; title: Panel; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    ref.current?.showModal()
  }, [])
  return (
    <dialog aria-label={title} ref={ref} onCancel={close}>
      <div className="row">
        <h2>{title === 'Cart' ? '' : title}</h2>
        <button type="button" onClick={home}>Home</button>
        <button aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      {children}
    </dialog>
  )
}

function Workspace({ token, exit }: { token: string; exit: (notice: string) => void }) {
  const api = useMemo(
    () => client(token, () => exit('Session expired. Please log in again.')),
    [token, exit],
  )
  const [profile, setProfile] = useState<Profile>(),
    [cart, setCart] = useState<Cart>()
  const [turns, show] = useState<Turn[]>([]),
    [pending, approve] = useState<Preview>()
  const [panel, open] = useState<Panel>(),
    [busy, wait] = useState(false),
    [error, fail] = useState('')
  const [draft, type] = useState(''),
    [suggestions, suggest] = useState<Results>(),
    [retry, refresh] = useState(0)
  const [home, setHome] = useState(true)
  const [restaurant, select] = useState('')
  const [cuisine, filter] = useState('')
  const [facts, describe] = useState<Record<string, Dish>>({})
  const [added, feedback] = useState('')
  const [catalogError, setCatalogError] = useState('')
  const cid = useRef<string | undefined>(undefined),
    feed = useRef<HTMLDivElement>(null)
  const locked = useRef(false)
  const channel = useRef<BroadcastChannel | undefined>(undefined)
  const dirty = useRef(false)
  const generation = useRef(0)
  async function reconcile() {
    if (locked.current) {
      dirty.current = true
      return
    }
    const current = ++generation.current
    try {
      const [p, c] = await Promise.all([api.profile(), api.cart()])
      if (generation.current !== current) return
      setCart(c)
      setProfile((old) => JSON.stringify(old) === JSON.stringify(p) ? old : p)
    } catch (e) {
      if (generation.current === current) fail(problem(e))
    }
  }
  useEffect(() => {
    const bus = typeof BroadcastChannel === 'undefined' ? undefined : new BroadcastChannel('twiggy-cart')
    channel.current = bus
    const sync = () => void reconcile()
    bus?.addEventListener('message', sync)
    window.addEventListener('focus', sync)
    return () => {
      generation.current++
      window.removeEventListener('focus', sync)
      bus?.close()
    }
  }, [api])
  const approvedProfile = useRef<Profile | undefined>(undefined)
  useEffect(() => {
    if (pending && (pending.cart.version !== cart?.version || approvedProfile.current !== profile)) {
      approve(undefined)
      fail('Your cart or profile changed. Review your order again.')
    }
  }, [cart, profile, pending])
  useEffect(() => {
    let live = true
    Promise.all([api.profile(), api.cart()])
      .then(([p, c]) => {
        if (live) {
          setProfile(p)
          setCart(c)
        }
      })
      .catch((e) => {
        if (live) fail(problem(e))
      })
    return () => {
      live = false
    }
  }, [api, retry])
  useEffect(() => {
    if (!cart?.items.length) {
      describe({})
      return
    }
    let live = true
    api.facts().then(data => { if (live) describe(data) }).catch(() => { if (live) describe({}) })
    return () => { live = false }
  }, [api, cart?.version])
  useEffect(() => {
    if (!profile || !home || busy) return
    let live = true
    suggest(undefined)
    setCatalogError('')
    api
      .discover(cid.current, restaurant)
      .then((data) => {
        if (live) suggest(data)
      })
      .catch((e) => {
        if (live) setCatalogError(problem(e))
      })
    return () => {
      live = false
    }
  }, [api, profile, retry, restaurant, home, busy, cart?.version])
  useEffect(() => {
    if (!home && (busy || pending)) feed.current?.scrollTo(0, feed.current.scrollHeight)
  }, [turns, busy, pending])

  async function run(action: () => Promise<void>, checkOrders = () => false) {
    if (locked.current) return
    locked.current = true
    generation.current++
    wait(true)
    fail('')
    try {
      await action()
    } catch (e) {
      approve(undefined)
      fail(problem(e))
      if (checkOrders() || e instanceof TypeError) open('Orders')
      try {
        setCart(await api.cart())
      } catch {
        /* Keep the original error visible. */
      }
    } finally {
      locked.current = false
      wait(false)
      if (dirty.current) {
        dirty.current = false
        void reconcile()
      }
    }
  }
  function send(message: string, reply?: string, display = message) {
    if (!profile || !cart || !message.trim() || locked.current) return
    open(undefined)
    approve(undefined)
    setHome(false)
    const turn: Turn = { profile, cart, request: display, text: '', tools: [], results: [] }
    const paint = () => show([...turns, { ...turn, tools: [...turn.tools], results: [...turn.results] }])
    paint()
    let orderWrite = Boolean(reply)
    void run(async () => {
      let preview: Preview | undefined
      let failure = ''
      await api.chat(message, cid.current, reply, (ev) => {
        switch (ev.type) {
          case 'conversation':
            cid.current = ev.data.conversation_id
            break
          case 'text':
            turn.text += ev.data.delta
            break
          case 'tool_start':
            if (['place_order', 'cancel_order'].includes(ev.data.name)) orderWrite = true
            turn.tools.push(ev.data)
            break
          case 'tool_end': {
            const last = turn.tools.length - 1
            turn.tools[last] = { ...turn.tools[last], ...ev.data }
            break
          }
          case 'cart':
            setCart(ev.data)
            if (ev.data.version !== cart?.version) channel.current?.postMessage('refresh')
            break
          case 'order':
            turn.order = ev.data
            break
          case 'results':
            turn.results.push(ev.data)
            break
          case 'preview':
            preview = ev.data
            break
          case 'conflict':
            failure = ev.data.conflicts.map(recovery).join(', ') || recovery(ev.data.code)
            break
          case 'error':
            failure = recovery(ev.data.code)
            break
        }
        paint()
      }, cart?.version)
      if (failure) throw new Error(failure)
      approvedProfile.current = profile
      approve(preview)
    }, () => orderWrite)
  }
  const notice = error && (
    <div role="alert">
      {error} <button onClick={() => fail('')}>Dismiss</button>
    </div>
  )
  if (!profile || !cart)
    return (
      <main className="loading">
        <Brand />
        {error ? (
          <>
            <p role="alert">{error}</p>
            <button
              onClick={() => {
                fail('')
                refresh(retry + 1)
              }}
            >
              Retry
            </button>
          </>
        ) : (
          <p role="status">Loading your kitchen…</p>
        )}
      </main>
    )
  function explore(id = '') {
    open(undefined)
    select(id)
    filter('')
    feedback('')
    suggest(undefined)
    refresh(n => n + 1)
    setHome(true)
    feed.current?.scrollTo(0, 0)
  }
  function reset() {
    explore()
    cid.current = undefined
    show([])
    approve(undefined)
    fail('')
    type('')
  }
  const basket = (
    <Basket
      cart={cart}
      busy={busy}
      edit={(id, n) =>
        run(async () => {
          approve(undefined)
          setCart(await api.change(id, n, cart.version, cid.current))
          channel.current?.postMessage('refresh')
        })
      }
      preview={() => send('Show me the order preview for checkout.')}
    />
  )
  const count = cart.items.reduce((n, i) => n + i.quantity, 0)
  return (
    <Facts.Provider value={facts}>
    <div className="shell">
      <header>
        <Brand />
        <button className="location" aria-label={profile.city + ', change delivery city in Profile'} onClick={() => open('Profile')}>
          <MapPin />
          {profile.city}
        </button>
        <nav>
          <button onClick={() => open('Orders')} aria-label="Orders">
            <ReceiptText />
            <span>Orders</span>
          </button>
          <button onClick={() => open('Profile')} aria-label="Profile">
            <UserRound />
            <span>Profile</span>
          </button>
          <button
            className="mobile"
            onClick={() => open('Cart')}
            aria-label={'Cart, ' + count + ' items'}
          >
            <ShoppingBag />
            {count}
          </button>
        </nav>
      </header>
      <main className="workspace">
        <section className="chat">
          <div className="row top">
            <button aria-pressed={home} onClick={() => explore()}>Home</button>
            <button aria-pressed={!home} onClick={() => {
              setHome(false)
              requestAnimationFrame(() => {
                feed.current?.scrollTo(0, feed.current.scrollHeight)
                document.querySelector<HTMLInputElement>('.composer input')?.focus()
              })
            }}><Sparkles /> Genie</button>
            <button disabled={busy} onClick={reset}>
              <Plus /> New chat
            </button>
          </div>
          <div className="feed" ref={feed} tabIndex={0} aria-label="Conversation">
            {home && (
              <>
                {!restaurant && <>
                <section className="hero">
                  <h1>
                    What are you
                    <br />
                    <i>craving?</i>
                  </h1>
                  <p>
                    Tell me your budget, tastes
                    <br />
                    or delivery time.
                  </p>
                </section>
                <div className="prompts">
                  {['Find dosa under ₹500', 'Something spicy', 'Delivery within 30 minutes'].map((q) => (
                    <button key={q} disabled={busy} onClick={() => send(q)}>
                      {q}
                    </button>
                  ))}
                </div>
                <h2>Explore {profile.city}</h2>
                </>}
                {restaurant && <button onClick={() => explore()}>← All restaurants</button>}
                {added && <p role="status">{added}</p>}
                {catalogError ? (
                  <div role="alert">
                    {catalogError} <button onClick={() => refresh(retry + 1)}>Retry</button>
                  </div>
                ) : !suggestions ? (
                  <p role="status">Finding dishes…</p>
                ) : (
                  <>
                    {'restaurants' in suggestions ? (
                      <label>Cuisine
                        <select value={cuisine} onChange={e => filter(e.target.value)}>
                          <option value="">All cuisines</option>
                          {[...new Set(suggestions.restaurants.map(m => m.restaurant.cuisine))].sort()
                            .map(c => <option key={c}>{c}</option>)}
                        </select>
                      </label>
                    ) : <h2>{suggestions.restaurant.name} · Menu</h2>}
                    <Choices data={suggestions} menu={explore} profile={profile} cart={cart}
                      cuisine={cuisine} busy={busy} add={dish => run(async () => {
                        approve(undefined)
                        feedback('')
                        setCart(await api.add(dish.id, cart.version, cid.current))
                        feedback(dish.name + ' added to your cart.')
                        channel.current?.postMessage('refresh')
                      })} />
                  </>
                )}
              </>
            )}
            {!home && !turns.length && <p>What would you like to eat? Tell me about your budget or dietary needs.</p>}
            <div hidden={home} role="log" aria-label="Chat messages">
              {turns.map((turn, index) => (
                <div key={index} className="turn">
                  <div className="bubble">{turn.request}</div>
                  <h3>
                    <Sparkles />
                    Genie
                  </h3>
                  {!!turn.tools.length && (
                    <details>
                      <summary>
                        {turn.tools.length} MCP tool {turn.tools.length === 1 ? 'call' : 'calls'} ·{' '}
                        {turn.tools.at(-1)?.label}
                      </summary>
                      {turn.tools.map((t, i) => (
                        <div className="trace" key={i}>
                          {t.label} <code>{t.name}</code>
                          <small>
                            {t.ok === undefined
                              ? busy && index === turns.length - 1
                                ? 'Running'
                                : 'Interrupted'
                              : (t.ok ? 'Completed' : 'Failed') + ' · ' + t.latency_ms + ' ms'}
                          </small>
                        </div>
                      ))}
                    </details>
                  )}
                  {turn.text && <div className="answer">{turn.text}</div>}
                  {turn.results.map((r, i) => (
                    <Choices key={i} data={r} busy={busy} profile={turn.profile} cart={turn.cart}
                      menu={explore} add={(dish, n) => send('Add ' + n + ' of ' + dish.id + ' to my cart',
                        undefined, 'Add ' + n + ' × ' + dish.name)} />
                  ))}
                  {turn.order && (
                    <button className="outline" onClick={() => open('Orders')}>
                      <Check />
                      Order {readable(turn.order.status)} · View orders
                    </button>
                  )}
                </div>
              ))}
            </div>
            {!home && pending && (
              <Approval
                key={pending.reply_to}
                preview={pending}
                busy={busy}
                answer={(s) => send(s, pending.reply_to)}
              />
            )}
            {!home && busy && (
              <div role="status" className="inline">
                <LoaderCircle className="spin" /> Working…
              </div>
            )}
          </div>
          {home && added && <button onClick={() => open('Cart')}>View cart · {count}</button>}
          {!panel && notice}
          <form
            className="composer"
            onSubmit={(e) => {
              e.preventDefault()
              if (draft.trim() && !busy) {
                send(draft.trim(), pending?.reply_to)
                type('')
              }
            }}
          >
            <input
              aria-label="Message Genie"
              maxLength={1500}
              value={draft}
              onChange={(e) => type(e.target.value)}
              placeholder={pending ? 'Reply yes or no to the preview…' : 'Ask Genie about food…'}
            />
            <button aria-label="Send message" className="primary" disabled={busy || !draft.trim()}>
              <ArrowUp />
            </button>
          </form>
          <small className="foot">Simulated orders · Review your cart before confirming</small>
        </section>
        <aside>{basket}</aside>
      </main>
      {panel && (
        <Modal home={() => explore()} title={panel} close={() => open(undefined)}>
          {notice}
          {panel === 'Orders' ? (
            <History api={api} />
          ) : panel === 'Cart' ? (
            basket
          ) : (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const p = preferences(new FormData(e.currentTarget))
                if (p.city !== profile.city && cart?.items.length &&
                    !window.confirm('Switch to ' + p.city + '? Your cart will be kept. Checkout is blocked until you remove incompatible items or switch back.')) return
                void run(async () => {
                  approve(undefined)
                  setProfile(await api.update(p))
                  channel.current?.postMessage('refresh')
                  setCart(await api.cart())
                  open(undefined)
                })
              }}
            >
              <Preferences profile={profile} />
              <button disabled={busy} className="primary">
                Save profile
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await api.logout()
                    exit('')
                  })
                }
              >
                <LogOut />
                Log out
              </button>
            </form>
          )}
        </Modal>
      )}
    </div>
    </Facts.Provider>
  )
}
function App() {
  const [token, login] = useState(''),
    [notice, set] = useState('')
  const exit = useMemo(
    () => (message: string) => {
      login('')
      set(message)
    },
    [],
  )
  return token ? <Workspace token={token} exit={exit} /> : <Account login={login} notice={notice} />
}
createRoot(document.getElementById('root')!).render(<App />)
