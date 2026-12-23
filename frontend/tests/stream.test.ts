import { test } from "node:test";
import assert from "node:assert/strict";
import { consumeSSE } from "../lib/stream";

test("SSE preserves split frames, UTF-8, and last event", async () => {
  const source = new TextEncoder().encode(
    'data: {"type":"token","text":"₹ dinner"}\r\n\r\ndata: {"type":"done","conversation_id":"abc"}\n\n',
  );
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      for (let i = 0; i < source.length; i += 3)
        c.enqueue(source.slice(i, i + 3));
      c.close();
    },
  });
  const events: unknown[] = [];
  await consumeSSE(stream, (e) => events.push(e));
  assert.deepEqual(events, [
    { type: "token", text: "₹ dinner" },
    { type: "done", conversation_id: "abc" },
  ]);
});

test("SSE handles comments, multi-line data, and final frame without a delimiter", async () => {
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      c.enqueue(
        new TextEncoder().encode(
          ': heartbeat\n\ndata: {"type":"token",\ndata: "text":"hello"}\n\ndata: {"type":"done","conversation_id":"tail"}',
        ),
      );
      c.close();
    },
  });
  const events: unknown[] = [];
  await consumeSSE(stream, (event) => events.push(event));
  assert.deepEqual(events, [
    { type: "token", text: "hello" },
    { type: "done", conversation_id: "tail" },
  ]);
  assert.equal(stream.locked, false);
});

test("malformed SSE JSON fails visibly and releases the reader", async () => {
  const stream = new ReadableStream<Uint8Array>({
    start(c) {
      c.enqueue(new TextEncoder().encode("data: invalid\n\n"));
      c.close();
    },
  });
  await assert.rejects(() => consumeSSE(stream, () => {}), SyntaxError);
  assert.equal(stream.locked, false);
});
