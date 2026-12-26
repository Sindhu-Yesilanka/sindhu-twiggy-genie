import test from 'node:test'
import assert from 'node:assert/strict'
import { mealPeriod, mealPicks } from '../src/meals.ts'

test('IST boundaries including midnight are independent of browser timezone', () => {
  for (const [utc, title] of [
    ['23:29', 'Late-night'], ['23:30', 'Breakfast'],
    ['05:29', 'Breakfast'], ['05:30', 'Lunch'],
    ['09:29', 'Lunch'], ['09:30', 'Evening snacks'],
    ['12:29', 'Evening snacks'], ['12:30', 'Dinner'],
    ['16:29', 'Dinner'], ['16:30', 'Late-night'], ['18:30', 'Late-night'],
  ]) assert.equal(mealPeriod(new Date('2026-12-26T' + utc + ':00Z')).title, title)
})

test('ranking preserves references, quantity-adjusted caps and the remaining order', () => {
  const breakfast = mealPeriod(new Date('2026-12-26T02:00Z'))
  const items = ['rice', 'dosa', 'idli', 'vada'].map((name, i) =>
    ({ dish: { name, price: 100 }, quantity: i === 1 ? 2 : 1 }))
  const group = mealPicks(items, 100, breakfast)
  assert.equal(group.matched, true)
  assert.equal(group.picks[0], items[2])
  assert.deepEqual(group.rest, items.slice(0, 2))
  const fallback = mealPicks(items.slice(0, 2), 100, breakfast)
  assert.equal(fallback.matched, false)
  assert.deepEqual(fallback.picks, [items[0]])
  assert.deepEqual(mealPicks(items, 99, breakfast).picks, [])
  assert.deepEqual(mealPicks([], 500, breakfast).picks, [])
})
