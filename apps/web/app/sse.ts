import { SSE_DATA_PREFIX, SSE_DONE, SSE_EVENT_SEPARATOR } from "./constants.ts";

export type AgentEvent = { thread_id?: string; token?: string; error?: string };

// Turn a response body into events. No network here: it only parses the stream it is given.
export async function* readEvents(body: ReadableStream<Uint8Array<ArrayBuffer>>): AsyncGenerator<AgentEvent> {
  // Events end with a blank line; a chunk may stop mid-event, so keep the tail.
  const reader = body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) return;
    const events = (buffer + value).split(SSE_EVENT_SEPARATOR);
    buffer = events.pop()!;
    for (const event of events) {
      const data = event.slice(SSE_DATA_PREFIX.length);
      if (data !== SSE_DONE) yield JSON.parse(data);
    }
  }
}
