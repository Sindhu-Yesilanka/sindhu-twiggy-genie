const { chromium } = require('playwright-core')
const assert = require('node:assert/strict')

const fs=require('node:fs'), crypto=require('node:crypto')
const url = process.argv[2]
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
const root='scratch/discovery-'+Date.now()
fs.mkdirSync(root,{recursive:true})
let stage='start'
;(async()=>{
const b=await chromium.launch({channel:'chrome',headless:true})
try{
const ctx=await b.newContext({viewport:{width:1360,height:930},deviceScaleFactor:1,locale:'en-IN',timezoneId:'Asia/Kolkata'})
const p=await ctx.newPage()
p.setDefaultTimeout(80000)
const button=name=>p.getByRole('button',{name,exact:true})
const click=name=>button(name).click()
const idle=async()=>{await p.locator('.top button:last-child:enabled').waitFor();await p.evaluate(()=>document.fonts.ready);await p.waitForTimeout(500);assert.equal(await p.getByRole('alert').count(),0)}
const shot=async(name,options={})=>{
await idle()
assert.equal(await p.locator('[name=email],[type=password]').count(),0)
assert(!/@example\.com|Bearer |[a-f0-9]{64}/i.test(await p.locator('body').innerText()))
await p.screenshot({path:root+'/'+name+'.png',animations:'disabled',...options})
console.log('captured',name)}
const send=async(msg)=>{await p.getByLabel('Message Genie').fill(msg);await click('Send message');await idle()}
stage='signup'
await p.goto(url,{timeout:120000})
await click('Create account')
await p.fill('[name=email]',crypto.randomUUID()+'@example.com')
await p.fill('[name=password]',crypto.randomUUID())
await p.fill('[name=address]','Demo kitchen')
await p.selectOption('[name=city]','Bengaluru')
await p.selectOption('[name=diet]','veg')
await p.check('[value=peanut]')
await click('Create account')
await p.locator('.cards article').first().waitFor()
await idle()
stage='home'
const meal = p.getByRole('region', {name:'Meal suggestions'})
assert.match(await meal.locator('h3').first().innerText(), /IST/)
const picks = meal.locator('article')
assert.ok(await picks.count() > 0 && await picks.count() <= 2)
for (const card of await picks.all()) {
  assert.match(await card.innerText(), /Within usual budget/)
  assert.match(await card.locator('.dietary b').innerText(), /Vegetarian/)
  assert.doesNotMatch(await card.locator('.dietary').innerText(), /peanut/i)
}
await shot('home',{type:'jpeg',quality:91,path:root+'/home.jpg'})
await p.setViewportSize({width:390,height:844})
await shot('mobile',{type:'jpeg',quality:92,path:root+'/mobile.jpg'})
await p.setViewportSize({width:1360,height:930})
  const fits = async () => {
    assert.ok(await p.evaluate(() => {
      const nodes = document.querySelectorAll('.shell, .feed, .cards, article, dialog[open]')
      return document.documentElement.scrollWidth <= innerWidth &&
        [...nodes].every(n => n.scrollWidth <= n.clientWidth + 1) &&
        document.querySelector('.composer').getBoundingClientRect().bottom <= innerHeight + 1
    }))
    assert.doesNotMatch(await p.locator('body').innerText(), /\b(?:D\d{4}|R\d{3})\b|confirmation_id|Bearer /)
  }
  const widths = [320, 360, 390, 430, 768, 1024, 1440]
  for (const width of widths) {
    stage = 'home ' + width
    await p.setViewportSize({width, height: 844})
    await fits()
    await click('Genie')
    await fits()
    await click('Home')
    await p.locator('.cards article').first().waitFor()
    if (width <= 960) {
      await p.locator('nav .mobile').click()
      await p.locator('dialog button').filter({hasText:'Home'}).click()
      await p.locator('.cards article').first().waitFor()
    }
    console.log('PASS navigation', width)
  }
  stage = 'cuisine'
  await p.getByLabel('Cuisine').selectOption({index:1})
  assert.ok(await p.locator('.cards article').count())
  await p.getByText('View menu',{exact:true}).first().click()
  await p.getByText(/All restaurants/).waitFor()
  await p.locator('.cards article').first().waitFor()
  for (const width of widths) {
    stage = 'menu ' + width
    await p.setViewportSize({width,height:740})
    await fits()
  }
  stage = 'manual add'
  await p.locator('.cards .outline').first().click()
  await p.locator('aside .line').waitFor()
  await p.locator('aside .dietary b').waitFor()
  await p.locator('aside .step button').first().click()
  await p.locator('aside .empty').waitFor()
  await idle()
  await click('Home')
  await p.locator('.cards article').first().waitFor()
  console.log('PASS menu, cart facts and removal')

stage='hinglish'
await send('Bhai, 300 ke andar kuch spicy veg khana chahiye.')
await p.locator('.turn .criteria').first().waitFor()
assert.match(await p.locator('.turn .criteria').first().innerText(), /300/)
await click('New chat')
stage='discover'
await send('Find vegetarian meals under 500 without peanuts')
await p.locator('.turn .cards article').first().waitFor()
await p.locator('.feed').evaluate(el=>el.scrollTop=0)
for (const width of widths) {
  stage='chat '+width
  await p.setViewportSize({width,height:780})
  await fits()
}
await p.setViewportSize({width:1360,height:930})
await p.locator('.feed').evaluate(el=>el.scrollTop=0)
await shot('discovery')
stage='add'
await p.locator('.turn .cards article button').first().click()
await p.locator('aside .line').waitFor()
await idle()
stage='preview'
await click('Review order')
await button('Confirm simulated order').waitFor()
await shot('checkout')
stage='simulated approval'
await click('Confirm simulated order')
await p.locator('.turn button').filter({hasText:/View orders/i}).last().waitFor()
await idle()

stage='tracking'
await click('Orders')
await p.locator('dialog article .status').waitFor()
const secret=p.locator('dialog article small').filter({hasText:/Order [0-9a-f-]{36}/})
assert.equal(await secret.count(),1)
await shot('tracking',{mask:[secret,p.locator('.answer').last()],maskColor:'#F0F0EB'})
await click('Cancel order')
await click('Confirm cancellation')
await p.locator('dialog .status').filter({hasText:/cancelled/i}).waitFor()
await click('Close')
await click('Profile')
await click('Log out')
await p.locator('[name=email]').waitFor()
console.log('cancellation and logout PASS')
}finally{await b.close()}
})().catch(e=>{console.error(stage,e.name,e.stack.split('\n').filter(l=>l.includes('browser-discovery.cjs:')).slice(-1));process.exitCode=1})
