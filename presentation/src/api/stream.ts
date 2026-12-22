import type { Cart, Conversation, Issue, Order, Preview } from "./contracts";
export type StreamEvent =
  | { type: "turn_started"; revision: number }
  | { type: "progress" | "recoverable_error"; message: string }
  | { type: "tool_started"; tool: string; message: string }
  | { type: "tool_finished"; tool: string; status: string; ms: number }
  | { type: "cart_updated"; cart: Cart }
  | { type: "order_changed"; order: Partial<Order> }
  | { type: "message_delta"; text: string }
  | { type: "preview_ready"; preview: Preview }
  | {
      type: "approval_required";
      decision_id: string;
      stage: string;
      total: string;
    }
  | { type: "blocked"; issue: Issue }
  | { type: "turn_completed"; conversation: Conversation };

export async function frames(
  response: Response,
  receive: (event: StreamEvent) => void,
) {
  if (
    !response.body ||
    !response.headers.get("content-type")?.includes("text/event-stream")
  )
    throw Error("Invalid stream");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let tail = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      const parts = (tail + value).split(/\r?\n\r?\n/);
      tail = parts.pop()!;
      for (const part of parts) {
        const content = part
          .split(/\r?\n/)
          .filter((line) => line.startsWith("data:"))
          .map((line) => line.slice(5).trimStart())
          .join("\n");
        if (content) receive(JSON.parse(content));
      }
    }
  } finally {
    await reader.cancel();
  }
}
