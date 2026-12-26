import { createContext, useContext, useEffect, useState } from 'react'
import { mealPeriod, mealPicks } from './meals'
import { ShoppingBag, Plus, Minus, Trash2, Clock3, Star, ShieldCheck, TriangleAlert } from 'lucide-react'
import {
  money,
  problem,
  readable,
  type Cart,
  type Profile,
  type Dish,
  type Preview,
  type Results,
  type Api,
  type Order,
} from './api'

export const Facts = createContext<Record<string, Dish>>({})
const diets: Record<string, string> = {
  veg: 'Vegetarian', nonveg: 'Non-vegetarian', egg: 'Contains egg',
  jain: 'Jain', eggetarian: 'Eggetarian',
}

function Dietary({ dish }: { dish?: Dish }) {
  return (
    <div className="dietary">
      {dish && <b>{diets[dish.veg_type]}{dish.jain_friendly && ' · Jain friendly'}</b>}
      <small>{!dish?.allergens ? 'Allergens unknown' : dish.allergens.length
        ? 'Listed allergens · ' + dish.allergens.map(readable).join(', ')
        : 'No allergens listed'}</small>
    </div>
  )
}

const caution = <small className="caution">Catalogue information only. Cross-contact with allergens is possible.</small>

export function Choices({ data, add, busy, menu, profile, cart, cuisine }: {
  data: Results
  add: (dish: Dish, quantity: number) => void
  menu: (id: string) => void
  busy: boolean
  profile: Profile
  cart: Cart
  cuisine?: string
}) {
  const items = 'restaurants' in data
    ? data.restaurants.filter(m => !cuisine || m.restaurant.cuisine === cuisine)
        .map(({ restaurant, best_match: m }) => ({
          dish: m.dish, quantity: m.quantity, restaurant, eta: m.eta_minutes,
        }))
    : data.dishes.map(dish => ({ dish, quantity: 1, restaurant: data.restaurant, eta: data.eta_by_dish[dish.id] }))
  const home = cuisine !== undefined && 'restaurants' in data
  const [period, setPeriod] = useState(() => mealPeriod(new Date()))
  useEffect(() => {
    if (!home) return
    const update = () => setPeriod(mealPeriod(new Date()))
    update()
    const timer = window.setInterval(update, 30000)
    return () => clearInterval(timer)
  }, [home])
  const group = home ? mealPicks(items, profile.budget, period) : null
  const f = data.filters ?? {}
  const excluded = [...new Set([...profile.allergens, ...cart.extra_allergens, ...(f.extra_allergens ?? [])])]
  const caps = [cart.max_total, f.max_total].filter((x): x is number => x != null)
  const times = [cart.max_eta, f.max_eta].filter((x): x is number => x != null)
  const criteria = [...new Set([
    profile.city, 'Profile · ' + diets[profile.diet],
    cart.requested_diet && diets[cart.requested_diet], f.requested_diet && diets[f.requested_diet],
    cuisine || f.cuisine, f.dish_category && diets[f.dish_category],
    excluded.length > 0 && 'Exclude ' + excluded.map(readable).join(', '),
    caps.length > 0 && 'Up to ' + money(Math.min(...caps)),
    times.length > 0 && 'Within ' + Math.min(...times) + ' min',
    f.min_rating != null && 'Restaurants rated ' + f.min_rating + '+',
    f.min_spice != null && 'Spice from ' + f.min_spice,
    f.max_spice != null && 'Spice up to ' + f.max_spice,
  ].filter(Boolean))]
  const cards = (rows: typeof items) => (
    <div className="cards">
      {rows.map(({ dish: d, restaurant: r, eta, quantity }) => (
        <article key={d.id}>
          <div className="row">
            <small>{r.cuisine}</small>
            <span className="rating"><Star size={13} fill="currentColor" /> Restaurant {r.rating}</span>
          </div>
          <strong>{r.name}</strong>
          <h3>{d.name}</h3>
          <small>Dish ★ {d.rating} · Spice {d.spice_level}/5</small>
          <Dietary dish={d} />
          <small>{eta} min {data.eta_source === 'delivery_pin' ? 'estimated to pin' : 'city estimate'}
            {d.price * quantity <= profile.budget ? ' · Within usual budget' : ' · Above usual budget'}
            {!!excluded.length && ' · No excluded allergen listed'}
          </small>
          <div className="row bottom">
            <b>{money(d.price * quantity)}{quantity > 1 && ' for ' + quantity}</b>
            <button className="outline" disabled={busy} aria-label={'Add ' + d.name}
              onClick={() => add(d, quantity)}><Plus /> Add</button>
          </div>
          {'restaurants' in data && <button disabled={busy} onClick={() => menu(r.id)}>View menu</button>}
        </article>
      ))}
    </div>
  )
  return <>
    <div className="criteria">{criteria.map(c => <span key={String(c)}>{c}</span>)}</div>
    {caution}
    {!items.length && <p role="status">No matching dishes. Try another cuisine or check your filters.</p>}
    {group && items.length > 0 && (
      <section aria-label="Meal suggestions">
        <h3>{period.title} · IST</h3>
        <small>{group.matched
          ? 'Picked by dish name within your usual budget.'
          : group.picks.length
            ? 'No time-specific matches. Here are other options within budget.'
            : 'No picks within your usual budget. Other results are listed below.'}</small>
        {group.picks.length > 0 && cards(group.picks)}
        {group.rest.length > 0 && <h3>More restaurants</h3>}
      </section>
    )}
    {cards(group?.rest ?? items)}
  </>
}

type Edit = (id: string, n: number) => void
function Summary({ cart: c, edit, busy }: { cart: Cart; edit?: Edit; busy: boolean }) {
  const facts = useContext(Facts)
  return (
    <>
      {c.items.length > 0 && caution}
      {c.items.map((i) => (
        <div className="line" key={i.dish_id}>
          <div className="row">
            <strong>{i.name ?? 'Unavailable dish'}</strong>
            <b>{money(i.total)}</b>
          </div>
          <div className="row">
            <small>
              {i.quantity} × {money(i.unit_price)}
            </small>
            {edit && (
              <div className="step">
                <button
                  disabled={busy}
                  aria-label={'Decrease ' + i.name}
                  onClick={() => edit(i.dish_id, i.quantity - 1)}
                >
                  {i.quantity === 1 ? <Trash2 /> : <Minus />}
                </button>
                {i.quantity}
                <button
                  disabled={busy}
                  aria-label={'Increase ' + i.name}
                  onClick={() => edit(i.dish_id, i.quantity + 1)}
                >
                  <Plus />
                </button>
              </div>
            )}
          </div>
          <Dietary dish={facts[i.dish_id]} />
          {!!i.conflicts?.length && <div role="alert">{i.conflicts.map(readable).join(', ')}</div>}
          {i.spice_level != null && <small>Spice {i.spice_level}/5</small>}
        </div>
      ))}
      {c.blocked && <div role="alert">Cart blocked · {c.conflicts.map(readable).join(', ')}</div>}
      <p className="limits">
        {[
          c.max_total !== null && 'Limit ' + money(c.max_total),
          c.max_eta !== null && 'Within ' + c.max_eta + ' min',
          c.requested_diet,
          c.extra_allergens.length > 0 && 'Avoid ' + c.extra_allergens.map(readable).join(', '),
        ]
          .filter(Boolean)
          .join(' · ')}
      </p>
      {c.eta_minutes !== null && (
        <small className="inline">
          <Clock3 /> {c.eta_source === 'delivery_pin' ? 'Estimated to pin' : 'City estimate'} · {c.eta_minutes} min
        </small>
      )}
      {c.above_default_budget && <p>Above your usual budget</p>}
      <h3 className="row">
        Total <span>{money(c.total)}</span>
      </h3>
    </>
  )
}
export function Basket({
  cart,
  busy,
  edit,
  preview,
}: {
  cart: Cart
  busy: boolean
  edit: Edit
  preview: () => void
}) {
  return (
    <>
      <h2>
        <ShoppingBag />
        Your cart
      </h2>
      {!cart.items.length ? (
        <div className="empty">
          <ShoppingBag size={48} />
          <h3>Your cart is empty</h3>
          <p>Choose a dish or ask Genie to add one for you.</p>
        </div>
      ) : (
        <>
          <Summary cart={cart} edit={edit} busy={busy} />
          <button className="primary" disabled={busy || cart.blocked} onClick={preview}>
            Review order
          </button>
          <small>
            {cart.requires_extra_confirmation
              ? 'Two approvals required above ₹2,000.'
              : 'You’ll confirm before placing the order.'}
          </small>
        </>
      )}
    </>
  )
}
export function Approval({
  preview: p,
  busy,
  answer,
}: {
  preview: Preview
  busy: boolean
  answer: (s: string) => void
}) {
  const [expired, set] = useState(Date.parse(p.expires_at) <= Date.now())
  useEffect(() => {
    const id = setTimeout(() => set(true), Math.max(0, Date.parse(p.expires_at) - Date.now()))
    return () => clearTimeout(id)
  }, [p])
  const extra = p.stage === 'EXTRA_APPROVAL_REQUIRED'
  return (
    <section className={'approval ' + (extra ? 'extra' : '')}>
      <h2>
        {extra ? <TriangleAlert /> : <ShieldCheck />}
        {extra ? 'Second approval required' : 'Review your order'}
      </h2>
      <p>
        {extra
          ? 'This order exceeds ₹2,000. Approve the amount again to place it.'
          : 'Simulated order · No payment will be taken.'}
      </p>
      <Summary cart={p.cart} busy={busy} />
      {expired ? (
        <div role="status">Preview expired. Request a new one from your cart.</div>
      ) : (
        <>
          <button className="primary" disabled={busy} onClick={() => answer('yes')}>
            {extra
              ? 'Approve ' + money(p.cart.total) + ' and place order'
              : p.cart.requires_extra_confirmation
                ? 'Confirm and continue'
                : 'Confirm simulated order'}
          </button>
          <button disabled={busy} onClick={() => answer('no')}>
            Decline
          </button>
        </>
      )}
    </section>
  )
}

export function History({ api }: { api: Api }) {
  const [cancelError, setCancelError] = useState('')
  const [orders, set] = useState<Order[]>(),
    [error, fail] = useState(''),
    [offset, page] = useState(0)
  const [pending, confirm] = useState(''),
    [busy, wait] = useState(false),
    [revision, reload] = useState(0)
  useEffect(() => {
    let live = true
    let timer: number
    async function load(previous?: Order[]) {
      try {
        const rows = previous
          ? await Promise.all(
              previous.map((o) =>
                ['CANCELLED', 'DELIVERED'].includes(o.status) ? o : api.track(o.order_id),
              ),
            )
          : await api.orders(offset)
        if (!live) return
        set(rows)
        fail('')
        if (rows.some((o) => !['CANCELLED', 'DELIVERED'].includes(o.status)))
          timer = window.setTimeout(() => load(rows), 15000)
      } catch (e) {
        if (live) fail(problem(e))
      }
    }
    if (!busy) void load()
    return () => {
      live = false
      clearTimeout(timer)
    }
  }, [api, offset, busy, revision])
  function go(n: number) {
    set(undefined)
    confirm('')
    page(n)
  }
  return (
    <>
      {error && (
        <div role="alert">
          {error} <button onClick={() => reload(revision + 1)}>Refresh</button>
        </div>
      )}
      {cancelError && <div role="alert">{cancelError}</div>}
      {!orders && !error && <p role="status">Loading orders…</p>}
      {orders?.length === 0 && <p>No orders here yet.</p>}
      {orders?.map((o) => (
        <article key={o.order_id}>
          <div className="row">
            <b className="status" role="status">
              {readable(o.status)}
            </b>
            <b>{money(o.total)}</b>
          </div>
          <small>
            {new Date(o.placed_at).toLocaleString()}
          </small>
          {o.items.map((i) => (
            <div key={i.dish_id}>
              {i.quantity} × {i.name}
            </div>
          ))}
          <small>Order {o.order_id}</small>
          {['PLACED', 'ACCEPTED'].includes(o.status) &&
            (pending !== o.order_id ? (
              <button disabled={busy} onClick={() => confirm(o.order_id)}>
                Cancel order
              </button>
            ) : (
              <div className="row">
                <button disabled={busy} onClick={() => confirm('')}>
                  Keep order
                </button>
                <button
                  disabled={busy}
                  onClick={async () => {
                    setCancelError('')
                    wait(true)
                    try {
                      const updated = await api.cancel(o.order_id)
                      set(orders.map((x) => (x === o ? updated : x)))
                      confirm('')
                    } catch (e) {
                      setCancelError(problem(e))
                    } finally {
                      wait(false)
                    }
                  }}
                >
                  Confirm cancellation
                </button>
              </div>
            ))}
        </article>
      ))}
      <div className="row">
        {offset > 0 && (
          <button disabled={busy} onClick={() => go(offset - 20)}>
            Newer
          </button>
        )}
        {orders?.length === 20 && (
          <button disabled={busy} onClick={() => go(offset + 20)}>
            Older
          </button>
        )}
      </div>
    </>
  )
}
