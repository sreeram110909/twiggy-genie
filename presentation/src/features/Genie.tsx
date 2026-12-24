import { Tracking } from "./Orders";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import {
  CakeSlice,
  Send,
  Plus,
  CheckCircle2,
  Clock,
  TriangleAlert,
  IndianRupee,
  Leaf,
  Flame,
  MessageCircleMore,
  CodeXml,
  ChevronDown,
  X,
} from "lucide-react";
import { Food, Mark } from "../components/Brand";
import { money } from "../lib/money";
import type { Genie } from "./useGenie";
import { IssueText } from "./Basket";
import { label, diets, menus } from "./Preferences";
import { DishPicture } from "./DishPicture";

export function Timer({ until, offset }: { until: string; offset: number }) {
  const [now, tick] = useState(Date.now);
  useEffect(() => {
    const i = setInterval(() => tick(Date.now()), 1000);
    return () => clearInterval(i);
  }, []);
  const seconds = Math.max(
    0,
    Math.ceil((Date.parse(until) - offset - now) / 1000),
  );
  return (
    <>
      {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}
    </>
  );
}
function Trace({ trace }: { trace: Genie["live"] }) {
  if (!trace.steps.length)
    return trace.progress ? <p role="status">{trace.progress}…</p> : null;
  return (
    <details
      className="trace"
      onToggle={(e) => {
        const transcript = e.currentTarget.closest(".transcript");
        if (
          e.currentTarget.open &&
          transcript &&
          e.currentTarget.closest(".answer") ===
            Array.from(transcript.querySelectorAll(".answer")).at(-1) &&
          !transcript.querySelector(".option")
        )
          transcript.lastElementChild?.scrollIntoView({ block: "nearest" });
      }}
    >
      <summary>
        <CodeXml size={18} /> MCP tool calls{" "}
        <small>
          {trace.steps.filter((step) => step.status).length} /{" "}
          {trace.steps.length} finished
        </small>
        <ChevronDown size={16} />
      </summary>
      {trace.steps.map((s, i) => (
        <div className="step" key={i}>
          {!s.status ? (
            <Clock />
          ) : [
              "ok",
              "previewed",
              "order_placed",
              "cancelled",
              "confirmation_declined",
              "requires_high_value_approval",
            ].includes(s.status) ? (
            <CheckCircle2 />
          ) : (
            <TriangleAlert />
          )}
          <code>{s.tool}</code>
          <span>{s.message}</span>
          <small>
            {s.status ? label(s.status) + " · " + s.ms + " ms" : "Running"}
          </small>
        </div>
      ))}
    </details>
  );
}

function Decision({ g }: { g: Genie }) {
  const {
    conversation: t,
    receipt_status: validity,
    matched_order_id: matched,
  } = g.snapshot;
  const id = t.decision_id,
    preview = t.preview;
  const high = t.state === "AWAITING_HIGH_VALUE_APPROVAL";
  const dialog = useRef<HTMLDialogElement>(null);
  const [declining, declineReview] = useState<string>();
  useEffect(() => {
    const modal = dialog.current;
    if (!modal || !g.review || !id) return;
    if (declining === id && !g.busy) {
      declineReview(undefined);
      act("decline", "No, go back");
      return;
    }
    // A refresh may temporarily disable the focused control. Only the open
    // receipt can receive Escape, and a different receipt cannot inherit it.
    function escape(event: KeyboardEvent) {
      if (event.key !== "Escape" || !modal?.open) return;
      event.preventDefault();
      if (!event.repeat && id) declineReview(id);
    }
    document.addEventListener("keydown", escape, true);
    if (!g.busy && !modal.open) modal.showModal();
    return () => document.removeEventListener("keydown", escape, true);
  });
  const [, tick] = useState(0);
  useEffect(() => {
    if (preview) {
      const handle = setTimeout(
        () => tick((n) => n + 1),
        Math.max(
          0,
          Date.parse(preview.expires_at) - Date.now() - g.session.offset + 5,
        ),
      );
      return () => clearTimeout(handle);
    }
  }, [preview, g.session.offset]);
  function act(
    action: "approve" | "decline" | "select" | "retry",
    text: string,
    option?: number,
  ) {
    if (id) void g.send({ action, decision_id: id, option }, text);
  }
  const decline = (
    <button
      className="pill"
      disabled={g.busy}
      onClick={() => act("decline", "No, go back")}
    >
      No, go back
    </button>
  );
  if (t.processing) return <p role="status">Checking your previous action…</p>;
  if (t.recovery_required)
    return (
      <section className="card stack">
        <h2>
          {t.recovery_kind === "place_order"
            ? "Did my order go through?"
            : "Interrupted request"}
        </h2>
        {matched ? (
          <>
            <p>
              Your order was placed. You can check its status without ordering
              again.
            </p>
            <button
              className="button"
              disabled={g.busy}
              onClick={() => g.send({ message: "track" }, "Check my order")}
            >
              Show placed order
            </button>
          </>
        ) : t.recovery_kind === "place_order" ? (
          <>
            <p>
              The purchase outcome is uncertain. Check your orders first. Only
              retry if you want to authorize the same request.
            </p>
            <Link className="link" to="/orders">
              Check orders
            </Link>
            {id ? (
              <div className="actions">
                <button
                  className="button"
                  disabled={g.busy}
                  onClick={() => act("retry", "Retry same order")}
                >
                  Retry same order
                </button>
                {decline}
              </div>
            ) : (
              <button
                className="pill"
                onClick={() =>
                  g.send({ message: "no" }, "Decline pending purchase")
                }
              >
                Decline pending purchase
              </button>
            )}
          </>
        ) : (
          <button
            className="button"
            disabled={g.busy}
            onClick={() => g.send({ message: "cart" }, "Check what completed")}
          >
            Check what completed
          </button>
        )}
      </section>
    );
  if (
    (preview &&
      Date.parse(preview.expires_at) <= Date.now() + g.session.offset) ||
    validity === "expired" ||
    validity === "stale"
  )
    return (
      <section className="card stack">
        <h2>
          {validity === "stale" ? "This receipt changed" : "Approval expired"}
        </h2>
        <p>Review the current basket before confirming again.</p>
        <button
          className="button"
          disabled={g.busy}
          onClick={() => g.send({ message: "preview" }, "Review again")}
        >
          Review again
        </button>
      </section>
    );
  if (!id) return null;
  if (preview) {
    const c = preview.cart;
    if (!g.review)
      return (
        <button className="button self-start" onClick={() => g.setReview(true)}>
          Review order · {money(c.total)}
        </button>
      );
    const trace = g.history.get(t.revision)?.trace;
    const name = g.profile.addresses.find((a) => a.is_default)?.label;
    return (
      <dialog
        key={id}
        className="review"
        aria-labelledby="review-title"
        ref={dialog}
        onCancel={(e) => {
          e.preventDefault();
          declineReview(id);
        }}
      >
        <section className={"stack approval " + (high ? "warning" : "")}>
          <div className="row">
            <h2 id="review-title">
              {high ? "Confirm this amount separately" : "Review order"}
            </h2>
            <button
              className="icon"
              disabled={g.busy}
              aria-label="Decline and close"
              onClick={() => act("decline", "No, go back")}
            >
              <X />
            </button>
          </div>
          {high && (
            <p>
              Orders above ₹2,000 require a second approval. No order has been
              placed yet.
            </p>
          )}
          <div className="flex items-center gap-2">
            <Clock size={18} /> Preview expires in{" "}
            <Timer until={preview.expires_at} offset={g.session.offset} />
          </div>
          <hr />
          <b>
            {c.restaurant?.name} · {c.eta_minutes} min
          </b>
          {c.items.map((i) => (
            <div className="review-item" key={i.dish_id}>
              <Food name={i.name} />
              <div className="grow">
                <div className="row">
                  <b>
                    {i.quantity} × {i.name}
                  </b>
                  <b>{money(i.line_total)}</b>
                </div>
                <small>
                  {diets[i.veg_type] || i.veg_type} ·{" "}
                  {i.allergens.length
                    ? "Contains " + i.allergens.map(label).join(", ")
                    : "No allergens listed"}
                </small>
              </div>
            </div>
          ))}
          <div className="row total">
            <b>Total</b>
            <b>{money(c.total)}</b>
          </div>
          <p>
            Deliver to {name} · {c.destination.city} · Estimated{" "}
            {new Date(preview.estimated_arrival).toLocaleTimeString("en-IN", {
              hour: "numeric",
              minute: "2-digit",
            })}
          </p>
          {trace && <Trace trace={trace} />}
          <small>Demo order only. No payment or delivery.</small>
          <div className="stack">
            <button
              className="button orange"
              disabled={g.busy}
              onClick={() => {
                if (
                  Date.parse(preview.expires_at) >
                  Date.now() + g.session.offset
                )
                  act(
                    "approve",
                    high ? "Confirm this amount" : "Yes, place order",
                  );
              }}
            >
              {high ? "Confirm amount" : "Yes, place order"} · {money(c.total)}
            </button>
            {decline}
          </div>
        </section>
      </dialog>
    );
  }
  if (t.decision_kind === "revise" && t.proposed_limits?.max_total)
    return (
      <div className="card stack">
        <b>
          Change this basket’s limit to{" "}
          {t.proposed_limits.strict_total ? "under " : ""}
          {money(t.proposed_limits.max_total)}?
        </b>
        <div className="actions">
          <button
            disabled={g.busy}
            className="button"
            onClick={() => act("approve", "Change this basket limit")}
          >
            Change limit
          </button>
          {decline}
        </div>
      </div>
    );
  if (!t.options.length) return null;
  const replace = t.decision_kind === "replace",
    switching = t.decision_kind === "switch";
  return (
    <div className="stack choices">
      {(switching || replace) && (
        <h3>
          {switching
            ? "Replace your entire basket?"
            : "Replace " +
              (g.snapshot.cart.items.find(
                (i) => i.dish_id === t.replace_dish_id,
              )?.name || "this item") +
              "?"}
        </h3>
      )}
      <div className="matches">
        {t.options.map((d, i) => (
          <section className="dish option" key={d.dish_id}>
            <DishPicture d={d} />
            <div className="caption">
              <h3>
                {t.quantity} × {d.name}
              </h3>
              <small>
                {d.restaurant}{d.restaurant_rating && " · Rated " + d.restaurant_rating + "/5"} · {diets[d.veg_type] || d.veg_type} · Spice{" "}
                {d.spice_level}/5
              </small>
              <p>
                {d.allergens.length
                  ? "Contains " + d.allergens.map(label).join(", ")
                  : "No allergens listed"}
              </p>
              <div className="row">
                <strong>{money(d.basket_total)} cart</strong>
                <button
                  className="button orange"
                  disabled={g.busy}
                  onClick={() => act("select", "Choose " + d.name, i + 1)}
                >
                  {switching ? (
                    "Switch cart"
                  ) : replace ? (
                    "Replace"
                  ) : (
                    <>
                      <Plus /> Add
                    </>
                  )}
                </button>
              </div>
              <details>
                <summary>{t.alternatives ? "Alternative details" : "Why this fits"}</summary>
                <p>
                  {money(d.unit_price)} each · {d.basket_eta_minutes} min ·
                  {t.alternatives ? "Individual choice only" : "Matches your current limits"}
                </p>
              </details>
            </div>
          </section>
        ))}
      </div>
      <div>{decline}</div>
    </div>
  );
}
function Greeting({ g }: { g: Genie }) {
  const hour = new Date().getHours();
  const title =
    hour < 5 || hour >= 23 ? (
      <>
        Looking for a<br />
        midnight snack?
      </>
    ) : hour < 12 ? (
      <>
        What’s for breakfast
        <br />
        today?
      </>
    ) : hour < 17 ? (
      <>
        What’s for lunch
        <br />
        today?
      </>
    ) : (
      <>
        What are you
        <br />
        craving tonight?
      </>
    );
  const live = g.aiReady;
  const chips = live
    ? [
        {
          Icon: IndianRupee,
          text: "Under ₹300",
          draft: "Show me dishes under ₹300",
        },
        {
          Icon: Clock,
          text: "In 30 min",
          draft: "Show me dishes within 30 minutes",
        },
        { Icon: Leaf, text: "Vegetarian", draft: "Show me vegetarian dishes" },
        { Icon: Flame, text: "Spicy", draft: "Find something spicy" },
      ]
    : [
        { Icon: MessageCircleMore, text: "My cart", draft: "cart" },
        { Icon: CakeSlice, text: "Desserts", draft: "Show desserts" },
      ];
  return (
    <div className="intro">
      <div className="greeting">
        <Mark />
        <h1>{title}</h1>
        <p>
          {live
            ? "Tell me your cravings, budget and delivery time."
            : "Ask for something sweet or spicy, or browse Explore."}
        </p>
        <Link className="mobile" to="/profile">
          {g.profile.addresses.find((a) => a.is_default)?.label} ·{" "}
          {g.snapshot.cart.destination.city}
        </Link>
      </div>
      <div className="suggestions">
        {chips.map(
          ({ Icon, text, draft }) => (
            <button
              key={text}
              onClick={() => {
                g.setDraft(draft);
                document.getElementById("composer")?.focus();
              }}
            >
              <Icon size={17} />
              {text}
            </button>
          ),
        )}
        {!live && (
          <Link className="pill" to="/explore">
            Explore menu
          </Link>
        )}
      </div>
    </div>
  );
}
export function Chat({ g }: { g: Genie }) {
  const { conversation: t, cart, effective_limits: limits } = g.snapshot;
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (t.options.length && !g.pending) {
      const bubbles = end.current?.parentElement?.querySelectorAll(".bubble");
      bubbles?.[bubbles.length - 1]?.scrollIntoView({ block: "start" });
      end.current?.parentElement
        ?.querySelector(".choice-summary")
        ?.scrollIntoView({ block: "nearest" });
    } else end.current?.scrollIntoView({ block: "end" });
  }, [t.revision, g.pending, g.live.steps.length, !!t.preview]);
  if (
    !t.messages.length &&
    !g.pending &&
    !t.processing &&
    !t.recovery_required &&
    !g.error
  )
    return <Greeting g={g} />;
  return (
    <div className="stack transcript">
      <h1 className="sr-only">Chat with Genie</h1>
      {t.messages.map((m, i) => {
        const record = g.history.get(m.revision ?? -1);
        if (m.role === "user")
          return (
            <div className="bubble" key={i}>
              {record?.input || label(m.action)}
            </div>
          );
        const last = i === t.messages.length - 1 && !g.pending;

        return (
          <section className="answer stack" key={i}>
            <b className="flex gap-2 items-center">
              <Mark />
              Genie
            </b>
            {record?.trace.issue && <IssueText issue={record.trace.issue} />}
            {last && t.options.length > 0 && t.offer_notice != null && (
              <div className="choice-summary flex flex-col gap-2">
                <h2>
                  {t.alternatives
                    ? "No exact match"
                    : t.options.length + (t.options.length === 1 ? " option" : " options") + " for your cart"}
                </h2>
                {t.offer_notice && <p className="message">{t.offer_notice}</p>}
                {t.alternatives && <b>Alternatives · Nothing added</b>}
                <small>
                  {menus[limits.diet]} ·{" "}
                  {limits.strict_total ? "Under" : "Up to"}{" "}
                  {money(limits.max_total)}
                  {limits.max_eta_minutes != null &&
                    " · Within " + limits.max_eta_minutes + " min"}
                  {limits.exclude_allergens.length > 0 &&
                    " · Excluding " +
                      limits.exclude_allergens.map(label).join(", ")}
                </small>
              </div>
            )}
            {(last && t.options.length > 0 && t.offer_notice != null) || (!last && m.text.length > 155) ? (
              <details>
                <summary>Full response</summary>
                <div className="message">{m.text}</div>
              </details>
            ) : (
              <div className="message">{m.text}</div>
            )}
            {record && <Trace trace={record.trace} />}
          </section>
        );
      })}
      {g.pending ? (
        <>
          <div className="bubble">{g.pending}</div>
          <b className="flex gap-2 items-center thinking">
            <Mark />
            Genie
          </b>
          <Trace trace={g.live} />
          <div role="status" className="message">
            {g.live.text}
          </div>
        </>
      ) : (
        <Decision g={g} />
      )}
      {g.error && !g.snapshot.matched_order_id && <p role="alert">{g.error}</p>}
      {!g.busy &&
        !t.recovery_required &&
        cart.items.length === 1 &&
        !t.options.length &&
        !t.preview && (
          <div className="actions">
            {["Make it two", "Something cheaper", "Review order"].map((s) => (
              <button
                key={s}
                className="pill"
                onClick={() => g.send({ message: s }, s)}
              >
                {s}
              </button>
            ))}
          </div>
        )}
      {!g.pending && t.order_id && t.state === "ORDER_PLACED" && (
        <Tracking key={t.order_id} id={t.order_id} g={g} compact />
      )}
      <div ref={end} />
    </div>
  );
}
export function Composer({ g }: { g: Genie }) {
  return (
    <>
      <form
        className="composer"
        onSubmit={(e) => {
          e.preventDefault();
          const value = g.draft.trim();
          if (value && !g.busy) {
            g.setDraft("");
            void g.send({ message: value }, value);
          }
        }}
      >
        <div className="field">
          <MessageCircleMore size={21} />
          <input
            id="composer"
            maxLength={1500}
            value={g.draft}
            placeholder={
              g.aiReady
                ? "Ask Genie for anything…"
                : "Try “I need something sweet” or “cart”"
            }
            aria-label="Message Genie"
            autoComplete="off"
            onChange={(e) => g.setDraft(e.target.value)}
          />
        </div>
        <button
          className="icon orange"
          aria-label="Send"
          disabled={
            g.busy ||
            !g.draft.trim() ||
            g.snapshot.conversation.recovery_required
          }
        >
          <Send />
        </button>
      </form>
      {g.session.account_kind === "registered" && g.session.live_inference_allowed ? (
        <label className="check ai-consent">
          <input type="checkbox" checked={g.aiConsent}
            onChange={(event) => g.setAiConsent(event.target.checked)} />
          <span><b>Enable AI chat</b> · I’m 18+, eligible in India and using sample details only.
            I agree Groq or Gemini may process, retain or review my filtered messages.</span>
        </label>
      ) : <p className="foot">
        {g.aiReady
          ? g.snapshot.conversation.messages.length
            ? "You can also add dishes in Explore."
            : "Try “Spicy veg under ₹300, within 30 min. No peanuts.”"
          : "Guided commands and manual ordering work without AI."}
      </p>}
    </>
  );
}
