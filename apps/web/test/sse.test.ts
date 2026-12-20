import { test } from "node:test";
import assert from "node:assert/strict";
import { readEvents } from "../app/sse.ts";

function stream(...chunks: string[]) {
  return new ReadableStream({
    start(c) {
      for (const chunk of chunks) c.enqueue(new TextEncoder().encode(chunk));
      c.close();
    },
  });
}

async function collect(body: ReadableStream) {
  const events = [];
  for await (const e of readEvents(body)) events.push(e);
  return events;
}

test("an event split across two chunks is parsed once", async () => {
  const events = await collect(stream('data: {"tok', 'en":"hi"}\n\n'));
  assert.deepEqual(events, [{ token: "hi" }]);
});

test("[DONE] is not yielded", async () => {
  const events = await collect(stream('data: {"token":"a"}\n\ndata: [DONE]\n\n'));
  assert.deepEqual(events, [{ token: "a" }]);
});
