// npm test: what is typed becomes formatting and back, and a long text is cut without losing any of it.
import { parse, split, unparse } from "../src/chat/text.ts";
import assert from "node:assert/strict";
const p = (s) => { const r = parse(s); return [r.text, r.marks.map((m) => `${m.t}:${m.o}:${m.l}${m.v ? `:${m.v}` : ""}`).join(" ")]; };
assert.deepEqual(p("a **b __c__** d"), ["a b c d", "bold:2:3 italic:4:1"]);
assert.deepEqual(p("2 ** 3 and x**"), ["2 ** 3 and x**", ""]);
assert.deepEqual(p("  `x**y**`  "), ["x**y**", "code:0:6"]);
assert.deepEqual(p("[**hi**](https://a.b/c) ||s||"), ["hi s", "link:0:2:https://a.b/c bold:0:2 spoiler:3:1"]);
assert.deepEqual(p("```js\nlet a\n```"), ["let a", "pre:0:5:js"]);
assert.deepEqual(p("****"), ["****", ""]);
for (const s of ["a **b __c__** d", "[**hi**](https://a.b/c) ||s||", "```js\nlet a\n```", "x `y` ~~z~~", "**__x__**"]) { const a = parse(s); const b = parse(unparse(a.text, a.marks)); const set = (r) => [r.text, r.marks.map((m) => JSON.stringify(m)).sort()]; assert.deepEqual(set(b), set(a), s); }
const long = "word ".repeat(2000); const parts = split(long.trim(), [{ t: "bold", o: 4090, l: 20 }]);
assert.ok(parts.length === 3 && parts.every((x) => x.text.length <= 4096) && parts.map((x) => x.text).join(" ") === long.trim() && parts[0].marks.length === 1 && parts[1].marks[0].o === 0);
assert.ok(split("😀".repeat(3000), []).every((x) => !/^[\udc00-\udfff]/.test(x.text)));
console.log("text ok");
