export interface Profile {
  city: string
  address: string | null
  diet: string
  allergens: string[]
  budget: number
}
export interface Line {
  spice_level: number | null
  dish_id: string
  name: string | null
  quantity: number
  unit_price: number | null
  total: number | null
  conflicts?: string[]
}
export interface Cart {
  eta_source: string
  version: number
  items: Line[]
  total: number | null
  eta_minutes: number | null
  blocked: boolean
  conflicts: string[]
  max_eta: number | null
  max_total: number | null
  requested_diet: string | null
  extra_allergens: string[]
  above_default_budget: boolean | null
  requires_extra_confirmation: boolean | null
}
export interface Order {
  order_id: string
  restaurant_id: string
  items: Line[]
  total: number
  eta_minutes: number
  placed_at: string
  status: 'PLACED' | 'ACCEPTED' | 'PREPARING' | 'OUT_FOR_DELIVERY' | 'DELIVERED' | 'CANCELLED'
}
export interface Preview {
  reply_to: string
  cart: Cart
  stage: 'CONFIRM' | 'EXTRA_APPROVAL_REQUIRED'
  expires_at: string
}
export interface Dish {
  jain_friendly: boolean
  spice_level: number
  id: string
  name: string
  price: number
  rating: number
  veg_type: string
  allergens: string[]
  prep_minutes: number
}
export interface Filters {
  requested_diet?: string
  extra_allergens?: string[]
  max_total?: number
  max_eta?: number
  min_spice?: number
  max_spice?: number
  min_rating?: number
  cuisine?: string
  dish_category?: string
}
type Restaurant = { id: string; name: string; rating: number; cuisine: string }
export interface Search {
  filters?: Filters
  eta_source: string
  restaurants: {
    restaurant: Restaurant
    best_match: { dish: Dish; eta_minutes: number; quantity: number }
  }[]
}
export type Results = Search | { filters?: Filters; restaurant: Restaurant; restaurant_id: string; dishes: Dish[]; eta_by_dish: Record<string, number>; eta_source: string }
type Events = {
  conversation: { conversation_id: string }
  text: { delta: string }
  cart: Cart
  order: Order
  preview: Preview
  results: Results
  conflict: { code: string; conflicts: string[] }
  error: { code: string }
  tool_start: { name: string; label: string }
  tool_end: { name: string; ok: boolean; latency_ms: number }
  metrics: unknown
  done: unknown
}
export type ChatEvent = { [K in keyof Events]: { type: K; data: Events[K] } }[keyof Events]
export const readable = (s: string) => s.replaceAll('_', ' ').toLowerCase()
export function recovery(code: string) {
  switch (code) {
    case 'budget_exceeded':
      return 'Over budget. Reduce the quantity or ask Genie to set a new order budget.'
    case 'eta_exceeded':
      return 'Choose a dish within your delivery time limit.'
    case 'mixed_restaurants':
      return 'Choose from the same restaurant or remove the current items first.'
    case 'stale_version':
    case 'item_not_found':
      return 'Your cart changed elsewhere. Check the latest quantities before editing again.'
    case 'stale_confirmation':
    case 'expired_confirmation':
    case 'invalid_confirmation':
      return 'This preview is no longer valid. Review your cart again.'
    case 'provider_unavailable':
      return 'Genie could not reach the language service. You can still review your cart.'
    case 'state_unavailable':
      return 'Conversation unavailable. Check your cart and orders before starting a new chat.'
    case 'write_uncertain':
    case 'unavailable':
    case 'transport_interrupted':
      return 'Connection interrupted. Check your cart and orders before trying again.'
    case 'invalid_input':
      return 'Check the dish, quantity and restrictions before trying again.'
    default:
      return readable(code)
  }
}
export const money = (n: number | null) => (n === null ? 'Unavailable' : '₹' + n.toLocaleString('en-IN'))
export const problem = (e: unknown) =>
  e instanceof Error && !(e instanceof TypeError)
    ? e.message
    : 'Connection interrupted. Check your cart and orders before trying again.'

export async function parseStream(body: ReadableStream<Uint8Array>, emit: (e: ChatEvent) => void) {
  const reader = body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) throw new Error('Stream interrupted. Check your cart and orders before retrying.')
      buffer += decoder.decode(value, { stream: true })
      let split
      while ((split = /\r?\n\r?\n/.exec(buffer))) {
        const lines = buffer.slice(0, split.index).split(/\r?\n/)
        buffer = buffer.slice(split.index + split[0].length)
        const type = lines
          .find((l) => l.startsWith('event:'))
          ?.slice(6)
          .trim()
        const data = lines
          .filter((l) => l.startsWith('data:'))
          .map((l) => l.slice(5))
          .join('\n')
        if (!type || !data) continue
        emit({ type, data: JSON.parse(data) } as ChatEvent)
        if (type === 'done') return
      }
    }
  } finally {
    await reader.cancel()
  }
}

export function client(token: string, expired: () => void) {
  async function request(path: string, method = 'GET', payload?: unknown) {
    const response = await fetch('/api/' + path, {
      method,
      redirect: 'error',
      cache: 'no-store',
      headers: {
        ...(token ? { Authorization: 'Bearer ' + token } : {}),
        ...(payload ? { 'Content-Type': 'application/json' } : {}),
      },
      body: payload ? JSON.stringify(payload) : undefined,
      signal: AbortSignal.timeout(path === 'chat' ? 140000 : 30000),
    })
    if (!response.ok) {
      if (response.status === 401 && token) expired()
      const { detail } = await response.json().catch(() => ({}))
      const message =
        detail?.conflicts?.map(recovery).join(', ') || (typeof detail === 'string' ? recovery(detail) : null)
      throw new Error(
        message ||
          (response.status === 422
            ? path.startsWith('auth/') ? 'Check your email, password and profile fields.' : recovery('invalid_input')
            : 'Service unavailable. Please try again later.'),
      )
    }
    return response
  }
  async function json<T>(path: string, method?: string, payload?: unknown): Promise<T> {
    return (await request(path, method, payload)).json()
  }
  return {
    auth: (mode: 'login' | 'signup', data: object) =>
      json<{ token: string }>('auth/' + mode, 'POST', data),
    logout: () => request('auth/logout', 'POST'),
    profile: () => json<Profile>('profile'),
    update: (data: Profile) => json<Profile>('profile', 'PATCH', data),
    cart: () => json<Cart>('cart'),
    change: (id: string, quantity: number, version: number, conversation?: string) =>
      quantity === 0
        ? json<Cart>('cart/items/' + id + '?expected_version=' + version, 'DELETE')
        : json<Cart>('cart/items/' + id + (conversation ? '?conversation_id=' + encodeURIComponent(conversation) : ''),
                     'PATCH', { quantity, expected_version: version }),
    discover: (conversation?: string, restaurant?: string) => {
      const query = new URLSearchParams()
      if (conversation) query.set('conversation_id', conversation)
      if (restaurant) query.set('restaurant_id', restaurant)
      return json<Results>('cart/discover?' + query)
    },
    facts: () => json<Record<string, Dish>>('cart/facts'),
    add: (dish_id: string, expected_version: number, conversation?: string) =>
      json<Cart>('cart/items' + (conversation ? '?conversation_id=' + encodeURIComponent(conversation) : ''),
        'POST', { dish_id, expected_version }),
    orders: (offset = 0) => json<Order[]>('orders?limit=20&offset=' + offset),
    track: (id: string) => json<Order>('orders/' + id),
    cancel: (id: string) => json<Order>('orders/' + id + '/cancel', 'POST'),
    async chat(
      message: string,
      conversation_id: string | undefined,
      reply_to: string | undefined,
      emit: (e: ChatEvent) => void,
      cart_version?: number,
    ) {
      const res = await request('chat', 'POST', { message, conversation_id, reply_to, cart_version })
      if (!res.body || !res.headers.get('content-type')?.includes('text/event-stream'))
        throw new Error('Chat unavailable.')
      await parseStream(res.body, emit)
    },
  }
}
export type Api = ReturnType<typeof client>
