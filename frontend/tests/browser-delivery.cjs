const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const url = process.argv[2]
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
let stage = 'signup'
async function exercise(browser) {
  const p = await browser.newPage({ viewport: { width: 1440, height: 1050 } })
  p.setDefaultTimeout(45000)
  await p.addInitScript(() => {
    const original = window.fetch
    window.fetch = async (...args) => {
      const response = await original(...args)
      if (args[0] === '/api/chat') window.streamCopy = response.clone().text()
      return response
    }
  })
  const click = name => p.getByRole('button', { name, exact: true }).click()
  const fill = (name, value) => p.locator('[name=' + name + ']').fill(String(value))
  const idle = () => p.waitForSelector('.top button:last-child:enabled')
  async function read(path) {
    const response = await p.request.get(url + '/api/' + path, { headers })
    assert.ok(response.ok())
    return response.json()
  }
  const cart = () => read('cart')
  // Leave room for direct stale-approval probes within the ten-turn window.
  let turns = 0
  async function turn(action) {
    if (turns && turns % 8 === 0) await p.waitForTimeout(61000)
    turns++
    const ready = p.waitForResponse(r => r.url() === url + '/api/chat')
    if (typeof action === 'function') await action()
    else {
      await p.getByLabel('Message Genie').fill(action)
      await click('Send message')
    }
    assert.equal((await ready).status(), 200)
    await idle()
    const stream = await p.evaluate(() => window.streamCopy)
    const events = {}
    for (const [, name, data] of stream.matchAll(/event: (\w+)\ndata: (.+)/g))
      (events[name] ??= []).push(JSON.parse(data))
    assert.ok(events.done && !events.error)
    assert.equal(events.metrics[0].turn.model_calls, 0)
    return events
  }
  const review = async () => (await turn(() => click('Review order'))).preview[0]
  const shot = name => p.locator('main.workspace').screenshot({ path: 'scratch/' + Date.now() + '-' + name + '.png' })
  async function save() {
    await click('Save profile')
    await p.locator('dialog').waitFor({ state: 'hidden' })
  }
  async function increase() {
    await p.locator('aside .step button').last().click()
    await idle()
  }
  async function pin(id) {
    const r = await (await p.request.get(url + '/api/restaurants/' + id)).json()
    await fill('address', 'Test destination ' + id)
    await fill('lat', r.lat)
    await fill('lng', r.lng)
  }
  await p.goto(url)
  await click('Create account')
  await fill('email', crypto.randomUUID() + '@example.com')
  await fill('password', crypto.randomUUID())
  await pin('R001')
  await p.selectOption('[name=diet]', 'veg')
  await p.check('[value=peanut]')
  const first = p.waitForRequest(r => r.url() === url + '/api/cart')
  await click('Create account')
  const headers = { authorization: await (await first).headerValue('authorization') }
  await idle()
  stage = 'A'
  const results = (await turn('Vegetarian dinner under ₹800 within 30 minutes')).results[0]
  const index = results.restaurants.findIndex(r => r.best_match.dish.price < 400)
  assert.ok(index >= 0)
  const match = results.restaurants[index].best_match
  assert.ok(match.eta_minutes <= 30 && match.dish.veg_type === 'veg')
  await turn(() => p.locator('.turn .cards button.outline').nth(index).click())
  await increase()
  const preview = await review()
  assert.equal(preview.cart.total, 2 * match.dish.price)
  assert.equal(preview.cart.eta_minutes, match.eta_minutes)
  const order = (await turn(() => click('Confirm simulated order'))).order[0]
  assert.equal(order.eta_minutes, match.eta_minutes)
  assert.equal(order.total, preview.cart.total)
  console.log('PASS A', match.dish.id, order.total, order.eta_minutes)
  stage = 'B'
  await click('New chat')
  await turn('Add D0001')
  const menu = (await read('restaurants/R001/menu')).dishes
  const byID = id => menu.find(d => d.id === id)
  const milder = (await turn('Swap this for something less spicy')).cart.at(-1)
  const replacement = byID(milder.items[0].dish_id)
  assert.ok(replacement.spice_level < byID('D0001').spice_level)
  assert.equal((await cart()).total, replacement.price)
  await shot('milder')
  console.log('PASS B', replacement.id, replacement.spice_level)
  stage = 'C'
  await turn('Remove it')
  await turn('Add D0001')
  const cheaper = (await turn('Replace the expensive item with a cheaper option')).cart.at(-1)
  assert.ok(cheaper.total < 343)
  assert.equal(cheaper.total, byID(cheaper.items[0].dish_id).price)
  console.log('PASS C', cheaper.items[0].dish_id, cheaper.total)
  stage = 'D/F'
  await turn('Remove it')
  await turn('Add D0001')
  const old = await review()
  assert.equal(old.cart.eta_minutes, 10)
  await click('Profile')
  await pin('R007')
  await save()
  assert.equal(await p.locator('.approval').count(), 0)
  const moved = await cart()
  assert.ok(moved.eta_minutes > 10)
  const stale = await turn('yes')
  assert.ok(!stale.order && !stale.tool_start?.some(t => t.name === 'place_order'))
  assert.equal((await read('orders')).length, 1)
  assert.equal((await review()).cart.eta_minutes, moved.eta_minutes)
  await shot('location')
  await turn(() => click('Decline'))
  console.log('PASS D/F 10 to', moved.eta_minutes, 'minutes, obsolete approval rejected')
  stage = 'E'
  await turn('Find food under ₹400')
  const before = await cart()
  for (const msg of ['Make it two', 'Add D0002', 'Add D0010']) {
    const response = await turn(msg)
    assert.ok(response.conflict)
    assert.equal((await cart()).version, before.version)
  }
  await increase()
  assert.equal((await cart()).version, before.version)
  await turn('Remove it')
  await click('New chat')
  for (const [id, diet, peanut] of [['D0002', 'nonveg', true], ['D0010', 'veg', false]]) {
    await click('Profile')
    await p.selectOption('[name=diet]', diet)
    await p.locator('[value=peanut]').setChecked(peanut)
    await save()
    await turn('Add ' + id)
    await click('Profile')
    await p.selectOption('[name=diet]', 'veg')
    await p.check('[value=peanut]')
    await save()
    const blocked = await cart()
    assert.ok(blocked.blocked)
    await increase()
    assert.equal((await cart()).version, blocked.version)
    await turn('Remove it')
  }
  console.log('PASS E chat and UI budget, diet, allergen rejections')
  stage = 'G'
  await turn('Add six D0001')
  assert.equal((await review()).cart.total, 2058)
  const second = await turn(() => click('Confirm and continue'))
  assert.equal(second.preview[0].stage, 'EXTRA_APPROVAL_REQUIRED')
  assert.equal((await read('orders')).length, 1)
  await shot('second')
  const placed = await turn(() => p.locator('.approval .primary').click())
  assert.equal(placed.order[0].total, 2058)
  console.log('PASS G two approvals for INR 2058')
  stage = 'H'
  await click('Orders')
  const latest = p.locator('dialog article').first()
  await latest.waitFor()
  assert.equal(await p.locator('dialog article').count(), 2)
  const path = 'orders/' + placed.order[0].order_id
  assert.ok(['PLACED', 'ACCEPTED'].includes((await read(path)).status))
  await latest.getByText('Cancel order').click()
  await latest.getByText('Confirm cancellation').click()
  await latest.getByText('cancelled', { exact: true }).waitFor()
  assert.equal((await read(path)).status, 'CANCELLED')
  console.log('PASS H history, authenticated tracking and cancellation')
}

;(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  try { await exercise(browser) } finally { await browser.close() }
})().catch(e => {
  console.error(stage, e.name, e.stack.split('\n').filter(s => s.includes('browser-delivery.cjs:')).join('\n'))
  process.exitCode = 1
})
