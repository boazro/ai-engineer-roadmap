import { describe, expect, it } from "@jest/globals";
import { readEvents } from "../app/sse";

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

describe("Receiving the agent's answer", () => {
  it("should show a word once, even when it arrives in pieces", async () => {
    const events = await collect(stream('data: {"tok', 'en":"hi"}\n\n'));
    expect(events).toEqual([{ token: "hi" }]);
  });

  it("should not show anything extra when the answer is finished", async () => {
    const events = await collect(stream('data: {"token":"a"}\n\ndata: [DONE]\n\n'));
    expect(events).toEqual([{ token: "a" }]);
  });
});
