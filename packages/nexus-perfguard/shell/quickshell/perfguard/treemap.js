.pragma library
// SPDX-License-Identifier: MIT
// Squarified treemap (Bruls, Huizing, van Wijk): areas follow the values, and
// each row is closed when one more tile would make its tiles less square.

function worst(row, sum, side) {
  const s2 = side * side, t2 = sum * sum
  return Math.max(s2 * row[0].area / t2, t2 / (s2 * row[row.length - 1].area))
}

// items: [{value, ...}] -> [{x, y, w, h, item}], biggest first
function layout(items, width, height) {
  const list = items.filter(i => i.value > 0).sort((a, b) => b.value - a.value)
  const total = list.reduce((s, i) => s + i.value, 0), out = []
  if (!total || width <= 0 || height <= 0) return out
  const scale = width * height / total
  const todo = list.map(i => ({ area: i.value * scale, item: i }))
  let x = 0, y = 0, w = width, h = height
  while (todo.length) {
    const side = Math.min(w, h)
    const row = [todo.shift()]
    let sum = row[0].area
    while (todo.length && worst(row.concat(todo[0]), sum + todo[0].area, side) <= worst(row, sum, side)) {
      sum += todo[0].area
      row.push(todo.shift())
    }
    const thick = todo.length ? sum / side : (w < h ? h : w)
    let at = 0
    for (const r of row) {
      const len = r.area / sum * side
      out.push(w < h ? { x: x + at, y: y, w: len, h: thick, item: r.item } : { x: x, y: y + at, w: thick, h: len, item: r.item })
      at += len
    }
    if (w < h) { y += thick; h -= thick } else { x += thick; w -= thick }
  }
  return out
}

// Every group keeps a tile that can be read; trouble makes it swell. What sleeps stays small.
function weigh(groups) {
  return groups.map(g => Object.assign({ value: 7 + (g.asleep ? 0 : Math.min(10, g.rss / 120)) + 1.6 * g.impact }, { group: g }))
}

// Is the drawn map wrong enough to move its tiles? Big changes count after 8 s. Small programs that
// come, go or trade places at the end of the list wait for 60 s.
function stale(drawn, now, age) {
  if (age < 8000) return false
  const far = k => Math.abs((now[k] || 7) - (drawn[k] || 7)) >= 0.25 * (drawn[k] || 7) + 3
  const keys = Object.keys(Object.assign({}, drawn, now))
  return keys.some(far) || (age >= 60000 && keys.some(k => drawn[k] === undefined || now[k] === undefined))
}
