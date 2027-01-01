import fs from "fs"
import assert from "assert"
const src = fs.readFileSync(new URL("../shell/quickshell/perfguard/treemap.js", import.meta.url), "utf8").replace(/^\.pragma.*$/m, "")
const { layout, weigh, stale } = new Function(src + "; return { layout, weigh, stale }")()
// The worked example from the original paper: 6x4, areas 6 6 4 3 2 2 1
const t = layout([6, 6, 4, 3, 2, 2, 1].map(value => ({ value })), 6, 4)
assert.deepEqual([t[0], t[1]].map(r => [r.x, r.y, r.w, r.h]), [[0, 0, 3, 2], [0, 2, 3, 2]])
for (let n = 0; n < 300; n++) {
  const W = 50 + Math.random() * 400, H = 50 + Math.random() * 600
  const items = Array.from({ length: 1 + n % 40 }, () => ({ value: Math.random() ** 4 * 100 + 1 }))
  const r = layout(items, W, H), total = items.reduce((s, i) => s + i.value, 0)
  assert.equal(r.length, items.length)
  for (const a of r) {
    assert(a.x >= -1e-6 && a.y >= -1e-6 && a.x + a.w <= W + 1e-6 && a.y + a.h <= H + 1e-6, "inside")
    assert(Math.abs(a.w * a.h - a.item.value / total * W * H) < 1e-3, "area follows value")
    for (const b of r) if (a !== b) assert(a.x + a.w <= b.x + 1e-6 || b.x + b.w <= a.x + 1e-6 || a.y + a.h <= b.y + 1e-6 || b.y + b.h <= a.y + 1e-6, "no overlap")
  }
}
assert.deepEqual(layout([], 10, 10), [])
const w = weigh([{ impact: 0, rss: 10 }, { impact: 90, rss: 10 }])
assert(w[1].value > 15 * w[0].value, "trouble swells")
const map = { a: 40, b: 12, c: 8 }
assert(!stale(map, { a: 90, b: 12, c: 8 }, 7000), "rests first")
assert(stale(map, { a: 90, b: 12, c: 8 }, 9000) && stale(map, { a: 40, b: 12, c: 8, d: 60 }, 9000) && stale(map, { b: 12, c: 8 }, 9000), "big changes")
assert(!stale(map, { a: 43, b: 13, d: 9 }, 50000) && stale(map, { a: 43, b: 13, d: 9 }, 61000), "small fry waits")
assert(!stale(map, { a: 43, b: 13, c: 8 }, 1e9), "nothing new, nothing moves")
console.log("treemap ok")
