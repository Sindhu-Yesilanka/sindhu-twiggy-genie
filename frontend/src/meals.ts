const clock = new Intl.DateTimeFormat('en-GB', {
  timeZone: 'Asia/Kolkata', hour: '2-digit', hourCycle: 'h23',
})

const windows = [
  { start: 22, title: 'Late-night', names: /\b(roll|noodles|rice)\b/i },
  { start: 18, title: 'Dinner', names: /\b(curry|dal|biryani|paneer)\b/i },
  { start: 15, title: 'Evening snacks', names: /\b(chaat|roll|vada)\b/i },
  { start: 11, title: 'Lunch', names: /\b(thali|rice|biryani|dal)\b/i },
  { start: 5, title: 'Breakfast', names: /\b(idli|dosa|paratha|vada)\b/i },
]

export function mealPeriod(instant: Date) {
  const hour = Number(clock.format(instant))
  return windows.find(w => hour >= w.start) ?? windows[0]
}

// Only rank the current authenticated, cuisine-filtered Home matches.
export function mealPicks<T extends { dish: { name: string; price: number }; quantity: number }>(
  items: T[], budget: number, period: ReturnType<typeof mealPeriod>,
) {
  const eligible = items.filter(item => item.dish.price * item.quantity <= budget)
  const matched = eligible.filter(item => period.names.test(item.dish.name))
  const picks = (matched.length ? matched : eligible).slice(0, 2)
  return {
    picks,
    matched: matched.length > 0,
    rest: items.filter(item => !picks.includes(item)),
  }
}
