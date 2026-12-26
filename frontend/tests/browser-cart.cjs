// Only run via backend.tests.browser_cart, which supplies a guarded loopback server.
const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')
const url = process.argv[2]
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)

async function exercise(browser) {
  const mobile = process.argv[3] === 'mobile'
  const ctx = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1400, height: 920 } })
  const p = await ctx.newPage()
  // Chrome may release the response body after the app cancels its SSE reader.
  await p.addInitScript(() => {
    const original = window.fetch
    window.fetch = async (...args) => {
      const response = await original(...args)
      if (args[0] === '/api/chat') window.lastChat = response.clone().text()
      return response
    }
  })
  ctx.setDefaultTimeout(60000)
  const email = crypto.randomUUID() + '@example.com'
  const password = crypto.randomUUID()
  const button = (name, page = p) => page.getByRole('button', { name, exact: true })
  const click = (name, page = p) => button(name, page).click()
  const idle = (page = p) => page.waitForSelector('.top button:last-child:enabled')
  const field = (page, name, value) => page.locator('[name=' + name + ']').fill(value)
  async function login(page, signup = false) {
    await page.goto(url)
    if (signup) await click('Create account', page)
    await field(page, 'email', email)
    await field(page, 'password', password)
    if (signup) {
      await field(page, 'address', 'Test kitchen')
      await page.selectOption('[name=city]', 'Delhi')
      await page.selectOption('[name=diet]', 'veg')
    }
    await click(signup ? 'Create account' : 'Log in', page)
    await idle(page)
  }
  const chat = async (msg) => {
    await p.getByLabel('Message Genie').fill(msg)
    await click('Send message')
    await idle()
    assert.equal(await p.getByRole('alert').count(), 0)
  }
  const quantity = async (n, page = p) => {
    await page.locator('aside .line').getByText(n + ' × ₹114', { exact: true }).waitFor()
    await page.locator('aside h3').getByText('₹' + n * 114, { exact: true }).waitFor()
  }
  const preview = async () => {
    const response = p.waitForResponse(r => r.url() === url + '/api/chat')
    await click('Review order')
    await button('Confirm simulated order').waitFor()
    const stream = await response
    const text = await p.evaluate(() => window.lastChat)
    const event = name => JSON.parse(text.split('event: ' + name + '\ndata: ')[1].split('\n')[0])
    return { conversation_id: event('conversation').conversation_id, reply_to: event('preview').reply_to,
             authorization: await stream.request().headerValue('authorization') }
  }
  async function replay({ authorization, ...reply }, count) {
    const headers = { authorization }
    const res = await ctx.request.post(url + '/api/chat', { headers, data: { ...reply, message: 'yes' } })
    assert.ok(res.ok())
    assert.ok(!(await res.text()).includes('event: order\n'))
    const history = await ctx.request.get(url + '/api/orders', { headers })
    assert.equal((await history.json()).length, count)
  }
  await login(p, true)
  await chat('Add one D1702 to my cart')
  if (mobile) {
    const fits = async () => assert.ok(await p.evaluate(() =>
      document.documentElement.scrollWidth <= window.innerWidth))
    await fits()
    await p.getByLabel('Message Genie').fill('What would you recommend for an outdoor picnic with my friends?')
    await click('Send message')
    await p.getByText(/could not reach the language service/).first().waitFor()
    await idle()
    await click('Cart, 1 items')
    await click('Increase Pav Bhaji')
    await p.locator('dialog .line').getByText(/2 .*114/).waitFor()
    await fits()
    await click('Close')
    await click('Profile')
    await click('Log out')
    await button('Log in').waitFor()
    await login(p)
    await click('Cart, 2 items')
    await p.locator('dialog .line').getByText(/2 .*114/).waitFor()
    console.log('PASS mobile outage, edit, logout and persisted quantity after login')
    return
  }
  await quantity(1)
  const inc = 'Increase Pav Bhaji'
  await button(inc).dblclick()
  await quantity(2)
  await click(inc)
  await quantity(3)
  await chat('Make it two')
  await quantity(2)
  assert.match(await p.locator('.answer').last().innerText(), /2 × Pav Bhaji.*₹228/)
  await p.locator('main.workspace').screenshot({ path: 'scratch/cart-' + Date.now() + '.png' })
  console.log('PASS D1702 chat 1, UI 3, chat 2, both totals INR 228')
  await chat('Remove it')
  await p.locator('aside .empty').waitFor()
  await chat('Add one D1702 to my cart')
  const old = await preview()
  await click(inc)
  await quantity(2)
  assert.equal(await p.locator('.approval').count(), 0)
  await replay(old, 0)
  console.log('PASS removal, re-add, UI invalidation and stale reply rejected')
  const second = await ctx.newPage()
  await login(second)
  await quantity(2, second)
  await click(inc, second)
  await quantity(3)
  await second.close()
  await login(p)
  await quantity(3)
  await chat('Change the quantity to two')
  await quantity(2)
  console.log('PASS second session refresh, reload, login and fresh conversation')
  const current = await preview()
  await click('Confirm simulated order')
  await p.locator('aside .empty').waitFor()
  await idle()
  await replay(current, 1)
  await click('Orders')
  await p.locator('dialog article').getByText('2 × Pav Bhaji').waitFor()
  assert.equal(await p.locator('dialog article').count(), 1)
  assert.match(await p.locator('dialog article').innerText(), /₹228/)
  console.log('PASS fresh checkout, one order INR 228, duplicate reply rejected')
  await click('Close')
  // The preceding ten chat requests include two replay attempts.
  await p.waitForTimeout(61000)
  await click('New chat')
  await p.locator('.cards article button').first().click()
  await p.locator('aside .line').waitFor()
  await idle()
  await chat('Remove it')
  await p.locator('aside .empty').waitFor()
  console.log('PASS suggestion card add followed by chat removal')
}

;(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true })
  try {
    await exercise(browser)
  } finally {
    await browser.close()
  }
})().catch(e => {
  console.error(e.name, e.stack.split('\n').filter(line => line.includes('browser-cart.cjs:')).join('\n'))
  process.exitCode = 1
})
