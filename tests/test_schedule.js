// 每日排程測試：node tests/test_schedule.js
// 1) 只有基礎題庫時，每天的題目與 v2.5.0 的公式完全相同
// 2) 新增題目不會改變新增當天與之前的題目，且隔天起優先播出
// 3) 一輪之內不重複
const fs = require('fs');
const path = require('path');
const assert = require('assert');
const root = path.join(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'index.html'), 'utf8');
const facts = JSON.parse(fs.readFileSync(path.join(root, 'facts.json'), 'utf8'));
const code = html.slice(html.indexOf('const SCHEDULE_ANCHOR_EPOCH_DAY'), html.indexOf('function formatChineseDate'));
const make = new Function('FACTS_INIT', `let FACTS = FACTS_INIT; ${code}; return { idx: getDayIndexForDate, set: f => { FACTS = f; } };`);
const legacy = (d, len) => { const e = Math.floor(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000); return ((e % len) + len) % len; };
const day = (base, offset) => { const d = new Date(base); d.setDate(d.getDate() + offset); return d; };

const base = facts.filter(f => !f.addedOn);
const s = make(base);
for (let i = -400; i < 1500; i++) {
  const d = day(new Date(2026, 11, 16), i);
  assert.strictEqual(s.idx(d), legacy(d, base.length), `base schedule differs on ${d.toDateString()}`);
}

const addDay = new Date(2026, 11, 20);
const before = [];
for (let i = -100; i <= 0; i++) before.push(s.idx(day(addDay, i)));
const extra = [1, 2, 3].map(k => ({ id: 'n' + k, addedOn: '2026-12-20' }));
s.set(base.concat(extra));
for (let i = -100; i <= 0; i++) assert.strictEqual(s.idx(day(addDay, i)), before[i + 100], 'adding facts changed an earlier day');
for (let k = 1; k <= 3; k++) assert.strictEqual(s.idx(day(addDay, k)), base.length + k - 1, 'new fact not shown first');

const seen = new Set();
const total = base.length + extra.length;
for (let i = 4; i < 4 + total - 3; i++) {
  const v = s.idx(day(addDay, i));
  assert.ok(!seen.has(v), 'repeat within a round');
  seen.add(v);
}
console.log('schedule tests passed');
