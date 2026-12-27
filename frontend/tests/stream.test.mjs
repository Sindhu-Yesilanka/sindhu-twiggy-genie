import test from 'node:test'
import assert from 'node:assert/strict'
import { parseStream, client, recovery } from '../src/api.ts'

function stream(data) {
  return new ReadableStream({
    start(c) {
      for (const b of new TextEncoder().encode(data)) c.enqueue(Uint8Array.of(b))
      c.close()
    },
  })
}
test('delivers split UTF-8 and CRLF events in order', async () => {
  const events = []
  await parseStream(
    stream(': hello\r\n\r\nevent: text\r\ndata: {"delta":"₹500"}\r\n\r\nevent: done\ndata: {}\n\n'),
    (e) => events.push(e),
  )
  assert.deepEqual(events, [
    { type: 'text', data: { delta: '₹500' } },
    { type: 'done', data: {} },
  ])
})
test('truncated and malformed streams cannot complete approval', async () => {
  await assert.rejects(
    parseStream(stream('event: preview\ndata: {}\n\n'), () => {}),
    /interrupted/,
  )
  await assert.rejects(
    parseStream(stream('event: order\ndata: bad\n\n'), () => {}),
    SyntaxError,
  )
})
test('chat uses bearer POST and submits only the current reply', async (t) => {
  t.mock.method(globalThis, 'fetch', async (url, opts) => {
    assert.equal(url, '/api/chat')
    assert.equal(opts.method, 'POST')
    assert.equal(opts.headers.Authorization, 'Bearer session')
    assert.deepEqual(JSON.parse(opts.body), {
      message: 'yes',
      reply_to: 'reply',
      conversation_id: 'chat',
    })
    return new Response(stream('event: done\ndata: {}\n\n'), {
      headers: { 'Content-Type': 'text/event-stream' },
    })
  })
  await client('session', () => {}).chat('yes', 'chat', 'reply', () => {})
})
test('expired session clears identity and never retries a write', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response('{}', { status: 401 }))
  let expired = false
  await assert.rejects(client('session', () => (expired = true)).change('D0001', 1, 4))
  assert.ok(expired)
  assert.equal(fetch.mock.callCount(), 1)
})

test('UI stepper binds the conversation and cart revision without replaying a conflict', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async (path, options) => {
    assert.equal(path, '/api/cart/items/D1702?conversation_id=chat')
    assert.equal(options.method, 'PATCH')
    assert.deepEqual(JSON.parse(options.body), { quantity: 3, expected_version: 1 })
    return Response.json({ detail: { conflicts: ['stale_version'] } }, { status: 409 })
  })
  await assert.rejects(client('session', () => {}).change('D1702', 3, 1, 'chat'), /changed elsewhere/)
  assert.equal(fetch.mock.callCount(), 1)
})

test('distinguishes validation, provider, transport and approval recovery', () => {
  assert.match(recovery('invalid_input'), /quantity/)
  assert.match(recovery('provider_unavailable'), /language service/)
  assert.match(recovery('transport_interrupted'), /interrupted/)
  assert.match(recovery('stale_confirmation'), /Review your cart/)
})

test('lost cancellation response makes one request only', async (t) => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => { throw new TypeError('offline') })
  await assert.rejects(client('session', () => {}).cancel('order'))
  assert.equal(fetch.mock.callCount(), 1)
})

test('cart errors give actionable guidance', () => {
  assert.match(recovery('budget_exceeded'), /quantity.*order budget/)
  assert.match(recovery('eta_exceeded'), /delivery time/)
  assert.match(recovery('mixed_restaurants'), /same restaurant/)
})
