import { Tracking } from "./Orders";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { ArrowUp, CheckCircle2, Clock, TriangleAlert } from "lucide-react";
import { Food, Mark } from "../components/Brand";
import { money } from "../lib/money";
import type { Genie } from "./useGenie";
import { IssueText } from "./Basket";
import { label, diets } from "./Preferences";
import { Discovery } from "./Discovery";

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
        if (
          e.currentTarget.open &&
          !e.currentTarget.closest(".transcript")?.querySelector(".option")
        )
          e.currentTarget
            .closest(".transcript")
            ?.lastElementChild?.scrollIntoView({ block: "end" });
      }}
    >
      <summary>
        {trace.steps.length} MCP {trace.steps.length === 1 ? "call" : "calls"} ·{" "}
        {trace.progress || trace.steps.at(-1)?.message}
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
    const name = g.profile.addresses.find((a) => a.is_default)?.label;
    return (
      <section className={"card stack approval " + (high ? "warning" : "")}>
        <h2>
          {high
            ? "Confirm this amount separately"
            : "Ready to place this order?"}
        </h2>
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
          <div key={i.dish_id}>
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
        ))}
        <p>
          Deliver to {name} · {c.destination.city} · Estimated{" "}
          {new Date(preview.estimated_arrival).toLocaleTimeString("en-IN", {
            hour: "numeric",
            minute: "2-digit",
          })}
        </p>
        <div className="actions">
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
        <small>Simulated order · No payment</small>
      </section>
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
    <div className="stack">
      <h3>
        {switching
          ? "Replace your entire basket?"
          : replace
            ? "Replace " +
              (g.snapshot.cart.items.find(
                (i) => i.dish_id === t.replace_dish_id,
              )?.name || "this item") +
              "?"
            : "Which option would you like?"}
      </h3>
      {t.options.map((d, i) => (
        <section className="card option" key={d.dish_id}>
          <div className="row">
            <Food name={d.name} />
            <div className="grow">
              <b>
                {t.quantity} × {d.name}
              </b>
              <p>
                {d.restaurant} · {d.basket_eta_minutes} min
              </p>
              <strong>{money(d.basket_total)} basket</strong>
            </div>
            <button
              className="button orange"
              disabled={g.busy}
              onClick={() => act("select", "Choose " + d.name, i + 1)}
            >
              {switching ? "Switch basket" : replace ? "Replace" : "Add"}
            </button>
          </div>
          <details open={i === 0}>
            <summary>Why this fits</summary>
            <p className="fits">
              {diets[d.veg_type] || d.veg_type} · Spice {d.spice_level}/5 ·{" "}
              {d.allergens.length
                ? "Contains " + d.allergens.map(label).join(", ")
                : "No allergens listed"}{" "}
              · {money(d.unit_price)} each
            </p>
          </details>
        </section>
      ))}
      <div>{decline}</div>
    </div>
  );
}
export function Chat({ g }: { g: Genie }) {
  const { conversation: t, cart } = g.snapshot;
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (t.options.length && !g.pending) {
      const bubbles = end.current?.parentElement?.querySelectorAll(".bubble");
      bubbles?.[bubbles.length - 1]?.scrollIntoView({ block: "start" });
    } else end.current?.scrollIntoView({ block: "end" });
  }, [t.revision, g.pending, g.live.steps.length, !!t.preview]);
  if (
    !t.messages.length &&
    !g.pending &&
    !t.processing &&
    !t.recovery_required &&
    !g.error
  )
    return <Discovery g={g} home />;
  return (
    <div className="stack transcript">
      <h1>Chat with Genie</h1>
      {t.messages.map((m, i) => {
        const record = g.history.get(m.revision ?? -1);
        if (m.role === "user")
          return (
            <div className="bubble" key={i}>
              {record?.input || label(m.action)}
            </div>
          );
        const last = i === t.messages.length - 1 && !g.pending;
        const request = t.messages[i - 1];
        return (
          <section className="answer stack" key={i}>
            <b className="flex gap-2 items-center">
              <Mark />
              Genie
            </b>
            {record && <Trace trace={record.trace} />}
            {record?.trace.issue && <IssueText issue={record.trace.issue} />}
            {(!last && m.text.length > 155) ||
            (last && (t.options.length || t.preview)) ? (
              <details
                open={
                  last &&
                  request?.role === "user" &&
                  request.action === "my usual"
                }
              >
                <summary>Full response</summary>
                <div className="message">{m.text}</div>
              </details>
            ) : (
              <div className="message">{m.text}</div>
            )}
          </section>
        );
      })}
      {g.pending ? (
        <>
          <div className="bubble">{g.pending}</div>
          <b className="flex gap-2 items-center">
            <Mark />
            Genie
          </b>
          <Trace trace={g.live} />
          <div className="message">{g.live.text}</div>
        </>
      ) : (
        <Decision g={g} />
      )}
      {g.session.inference_status === "exhausted" && (
        <section className="card stack">
          <h3>Your AI turns are used up</h3>
          <p>
            You can still browse the menu, change your basket and review an
            order.
          </p>
          <Link to="/explore" className="button">
            Explore dishes
          </Link>
        </section>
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
      <input
        id="composer"
        maxLength={1500}
        value={g.draft}
        placeholder="Message Genie…"
        aria-label="Message Genie"
        autoComplete="off"
        onChange={(e) => g.setDraft(e.target.value)}
      />
      <button
        className="icon orange"
        aria-label="Send"
        disabled={
          g.busy || !g.draft.trim() || g.snapshot.conversation.recovery_required
        }
      >
        <ArrowUp />
      </button>
    </form>
  );
}
