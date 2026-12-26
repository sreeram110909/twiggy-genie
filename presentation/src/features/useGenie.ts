import { useReducer, useRef, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { api, request, ApiError, errorText } from "../api/client";
import type {
  Input,
  Snapshot,
  Profile,
  Session,
  Issue,
} from "../api/contracts";
import { frames, type StreamEvent } from "../api/stream";

type Step = { tool: string; message: string; status?: string; ms?: number };
type Trace = { steps: Step[]; text: string; progress?: string; issue?: Issue };
type RecordTurn = { input: string; trace: Trace };
function reduce(t: Trace, e: StreamEvent): Trace {
  switch (e.type) {
    case "turn_started":
      return empty;
    case "progress":
      return { ...t, progress: e.message };
    case "tool_started":
      return {
        ...t,
        progress: e.message,
        steps: [...t.steps, { tool: e.tool, message: e.message }],
      };
    case "tool_finished":
      return {
        ...t,
        progress: "",
        steps: t.steps.map((s, i) =>
          i === t.steps.length - 1 && s.tool === e.tool
            ? { ...s, status: e.status, ms: e.ms }
            : s,
        ),
      };
    case "message_delta":
      return { ...t, text: t.text + e.text };
    case "turn_completed":
      return { ...t, progress: "" };
    case "blocked":
      return { ...t, issue: e.issue };
    default:
      return t;
  }
}
const empty: Trace = { steps: [], text: "" };
// Display only. The server owns revisions, constraints and purchase decisions.
const historyKey = "twiggy.recentInputs";
export function clearRecentInputs() {
  try { sessionStorage.removeItem(historyKey); } catch { /* Storage disabled. */ }
}
function recentInputs(marker: string) {
  const turns = new Map<number, RecordTurn>();
  try {
    const saved = JSON.parse(sessionStorage.getItem(historyKey) || "null");
    if (saved?.marker === marker && Array.isArray(saved.inputs)) {
      for (const [revision, input] of saved.inputs.slice(-4)) {
        if (Number.isInteger(revision) && typeof input === "string")
          turns.set(revision, { input, trace: empty });
      }
    }
  } catch { /* An unreadable cache must never block chat. */ }
  return turns;
}
export type AccessState = Session & { offset: number };
export function useGenie(session: AccessState) {
  const client = useQueryClient(),
    navigate = useNavigate();
  const [aiConsent, setAiConsent] = useState(false);
  const optedIn = session.account_kind === "demo" || aiConsent;
  const aiReady = optedIn && session.inference_status === "available";
  const [review, setReview] = useState(true);
  const [live, update] = useReducer(reduce, empty),
    [pending, setPending] = useState("");
  const [history, remember] = useState(() => recentInputs(session.session_marker));
  useEffect(() => {
    const inputs = Array.from(history, ([revision, turn]) => [revision, turn.input]);
    try {
      sessionStorage.setItem(historyKey, JSON.stringify({ marker: session.session_marker, inputs }));
    } catch { /* Chat still works in memory. */ }
  }, [history, session.session_marker]);
  const [error, report] = useState(""),
    [draft, setDraft] = useState("");
  const [finishing, finish] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const profile = useQuery({
    queryKey: ["profile"],
    queryFn: ({ signal }) => api<Profile>("/profile", undefined, "GET", signal),
  });
  const snapshot = useQuery({
    queryKey: ["snapshot"],
    queryFn: ({ signal }) => api<Snapshot>("/chat", undefined, "GET", signal),
    enabled: session.chat_available,
    refetchInterval: (q) =>
      !pending && q.state.data?.conversation.processing ? 3500 : false,
  });
  const state = snapshot.data,
    conversation = state?.conversation;
  const busy =
    finishing ||
    !!pending ||
    !!conversation?.processing ||
    snapshot.isFetching ||
    !!snapshot.error;
  useEffect(() => {
    const refresh = () => {
      if (document.visibilityState === "visible" && !controller.current) {
        void profile.refetch();
        void snapshot.refetch();
      }
    };
    const channel = new BroadcastChannel("twiggy-updates");
    channel.onmessage = refresh;
    document.addEventListener("visibilitychange", refresh);
    return () => {
      channel.close();
      controller.current?.abort();
      document.removeEventListener("visibilitychange", refresh);
    };
  }, []);
  async function reload() {
    await Promise.all([
      snapshot.refetch(),
      profile.refetch(),
      client.invalidateQueries({ queryKey: ["catalogue"] }),
      client.invalidateQueries({ queryKey: ["session"] }),
    ]);
  }
  async function send(input: Input, label: string) {
    if (!state || busy || controller.current) return;
    const abort = new AbortController();
    controller.current = abort;
    setPending(label);
    report("");
    const manual = "basket_edit" in input;
    setReview(!manual);
    if (!manual) navigate("/genie");
    let trace = empty,
      completed = false;
    update({ type: "turn_started", revision: state.conversation.revision });
    try {
      const res = await request(
        "/chat",
        {
          ...input,
          ...("message" in input && aiConsent ? { ai_consent: true } : {}),
          event_id: crypto.randomUUID(),
          expected_revision: state.conversation.revision,
        },
        "POST",
        AbortSignal.any([abort.signal, AbortSignal.timeout(60000)]),
      );
      await frames(res, (event) => {
        if (event.type === "recoverable_error") throw Error("Interrupted");
        trace = reduce(trace, event);
        update(event);
        if (event.type === "cart_updated")
          client.setQueryData<Snapshot>(
            ["snapshot"],
            (s) => s && { ...s, cart: event.cart },
          );
        if (event.type === "turn_completed") {
          completed = true;
          finish(true);
          setPending("");
          const c = event.conversation;
          if (manual && (c.recovery_required || (!c.preview && c.decision_id)))
            navigate("/genie");
          remember((old) =>
            new Map([...old].slice(-3)).set(c.revision, {
              input: label,
              trace,
            }),
          );
          client.setQueryData<Snapshot>(
            ["snapshot"],
            (s) =>
              s && {
                ...s,
                conversation: c,
                receipt_status: undefined,
                matched_order_id: undefined,
              },
          );
        }
      });
      if (!completed) throw Error("Incomplete stream");
    } catch (e) {
      if (!abort.signal.aborted)
        report(
          e instanceof ApiError
            ? e.status === 409
              ? "Another action changed this conversation. Review the refreshed basket."
              : errorText(e)
            : "Connection interrupted. Check the refreshed basket and orders before continuing. Nothing was retried.",
        );
    } finally {
      if (!abort.signal.aborted) {
        await reload();
        const channel = new BroadcastChannel("twiggy-updates");
        channel.postMessage("refresh");
        channel.close();
        setPending("");
      }
      controller.current = null;
      finish(false);
    }
  }
  return {
    session,
    aiConsent, setAiConsent, aiReady,
    review,
    setReview,
    profile: profile.data!,
    snapshot: state!,
    loading: profile.isPending || snapshot.isPending,
    failed: !!profile.error || !!snapshot.error,
    send,
    busy,
    pending,
    live,
    history,
    draft,
    setDraft,
    error,
    reload,
  };
}
export type Genie = ReturnType<typeof useGenie>;
