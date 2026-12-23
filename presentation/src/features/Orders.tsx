import { useState, useEffect, useRef } from "react";
import { Link, useParams } from "react-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, ShoppingBag } from "lucide-react";
import { Food, Mark } from "../components/Brand";
import { label } from "./Preferences";
import { money } from "../lib/money";
import { api, request, errorText } from "../api/client";
import type { Order } from "../api/contracts";
import { frames } from "../api/stream";
import type { Genie } from "./useGenie";

const stages = [
  "PLACED",
  "ACCEPTED",
  "PREPARING",
  "OUT_FOR_DELIVERY",
  "DELIVERED",
];
const terminal = (s: string) => ["DELIVERED", "CANCELLED"].includes(s);
const status = (s: string) => label(s.toLowerCase());
const date = (value: string) =>
  new Date(value).toLocaleString("en-IN", {
    day: "numeric",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
  });

export function Orders() {
  const [offset, page] = useState(0),
    [filter, choose] = useState("All");
  const result = useQuery({
    queryKey: ["orders", offset],
    queryFn: () =>
      api<{ orders: Order[]; more: boolean }>("/orders?offset=" + offset),
    refetchInterval: (q) =>
      q.state.data?.orders.some((o) => !terminal(o.order_status))
        ? 10000
        : false,
  });
  const orders = result.data?.orders.filter(
    (o) =>
      filter === "All" ||
      (filter === "Active"
        ? !terminal(o.order_status)
        : filter.toUpperCase() === o.order_status),
  );
  return (
    <div className="stack">
      <h1>Your orders</h1>
      <div className="actions">
        {["All", "Active", "Delivered", "Cancelled"].map((k) => (
          <button
            key={k}
            className={"pill " + (k === filter ? "active" : "")}
            onClick={() => choose(k)}
          >
            {k}
          </button>
        ))}
      </div>
      {result.error ? (
        <p role="alert">{errorText(result.error)}</p>
      ) : !orders ? (
        <p>Checking orders…</p>
      ) : orders.length === 0 ? (
        <p className="notice">No matching orders on this page.</p>
      ) : (
        orders.map((o) => (
          <Link
            className="card listing"
            key={o.order_id}
            to={"/orders/" + o.order_id}
          >
            <Food name={o.items[0].name} />
            <div>
              <h3>
                {o.restaurant} · {money(o.total)}
              </h3>
              <p>
                {o.items[0].quantity} × {o.items[0].name}
                {o.items.length > 1
                  ? " + " + (o.items.length - 1) + " more"
                  : ""}
              </p>
              <small>
                {status(o.order_status)} · {date(o.placed_at)}
              </small>
            </div>
            <ChevronRight />
          </Link>
        ))
      )}
      <div className="actions">
        {offset > 0 && (
          <button className="pill" onClick={() => page(offset - 12)}>
            Newer
          </button>
        )}
        {result.data?.more && (
          <button className="pill" onClick={() => page(offset + 12)}>
            Older
          </button>
        )}
      </div>
    </div>
  );
}
export function OrderPage({ g }: { g: Genie }) {
  const { orderId } = useParams();
  return (
    <div className="stack">
      <Link className="link" to="/orders">
        All orders
      </Link>
      <Tracking key={orderId} id={orderId!} g={g} />
    </div>
  );
}

export function Tracking({
  id,
  g,
  compact = false,
}: {
  id: string;
  g: Genie;
  compact?: boolean;
}) {
  const client = useQueryClient();
  const [fallback, poll] = useState(false),
    [live, connected] = useState(false),
    [pending, busy] = useState(false),
    [error, report] = useState("");
  const dialog = useRef<HTMLDialogElement>(null);
  const path = "/orders/" + id;
  const key = ["order", id];
  const result = useQuery({
    queryKey: key,
    queryFn: () => api<Order>(path),
    refetchInterval: (q) =>
      fallback &&
      q.state.data?.order_status &&
      !terminal(q.state.data.order_status)
        ? 7000
        : false,
  });
  const o = result.data;
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    if (compact && o?.order_id) panel.current?.scrollIntoView({ block: "end" });
  }, [compact, o?.order_id]);
  const active = !!o?.order_status && !terminal(o.order_status);
  useEffect(() => {
    if (!active) return;
    const ctl = new AbortController();
    async function follow() {
      try {
        const response = await request(
          path + "/events",
          undefined,
          "GET",
          ctl.signal,
        );
        await frames(response, (event) => {
          if (event.type === "order_changed" && event.order.order_id === id) {
            connected(true);
            client.setQueryData<Order>(
              key,
              (old) => old && { ...old, ...event.order },
            );
          }
        });
      } catch {
        /* An ended or interrupted stream hands off to authenticated GETs. */
      } finally {
        if (!ctl.signal.aborted) {
          connected(false);
          poll(true);
          void result.refetch();
        }
      }
    }
    void follow();
    return () => ctl.abort();
  }, [id, active]);
  async function cancel(confirm: boolean) {
    busy(true);
    report("");
    try {
      if (!confirm) {
        const fresh = await result.refetch({ throwOnError: true });
        if (fresh.data?.can_cancel) dialog.current?.showModal();
        else report("Preparation has begun or cancellation is unavailable.");
        return;
      }
      dialog.current?.close();
      const updated = await api<Order>(path + "/cancel", {});
      if (updated.order_status !== "CANCELLED")
        report("The order could no longer be cancelled.");
      await client.invalidateQueries({ queryKey: ["orders"] });
      await g.reload();
    } catch {
      report("Check the latest status. No cancellation was retried.");
    } finally {
      await result.refetch();
      busy(false);
    }
  }
  if (result.error)
    return (
      <button className="pill" onClick={() => result.refetch()}>
        Refresh order status
      </button>
    );
  if (!o) return <p>Checking order…</p>;
  if (!o.order_status) return <p role="alert">Order unavailable.</p>;
  const stage = stages.indexOf(o.order_status);
  return (
    <section ref={panel} className="card stack tracking">
      <div className="row">
        <h2>
          <ShoppingBag size={22} /> Order #{id.slice(0, 8)}
        </h2>
        <small>
          {active
            ? live && !fallback
              ? "Live updates"
              : fallback
                ? "Periodic updates"
                : "Connecting…"
            : status(o.order_status)}
        </small>
      </div>
      <div className="order-state">
        <Mark />
        <div>
          <h2 role="status">{status(o.order_status)}</h2>
          <p>
            {o.restaurant || o.restaurant_id} · {money(o.total)}
          </p>
        </div>
      </div>
      {stage >= 0 && (
        <ol>
          {stages.map((s, i) => (
            <li
              key={s}
              aria-current={stage === i ? "step" : undefined}
              className={stage >= i ? "done" : ""}
            >
              {status(s)}
            </li>
          ))}
        </ol>
      )}
      {!compact && (
        <>
          <p>
            Placed {date(o.placed_at)} · Original estimate {o.eta_minutes} min
          </p>
          {o.items.map((i) => (
            <div key={i.dish_id} className="listing">
              <Food name={i.name} />
              <b>
                {i.quantity} × {i.name}
              </b>
              <strong>{money(i.line_total)}</strong>
            </div>
          ))}
          <small>Order ID · {id}</small>
        </>
      )}
      <div className="actions">
        {compact && (
          <Link className="pill" to={path}>
            View receipt
          </Link>
        )}
        {o.can_cancel && (
          <button
            disabled={pending}
            className="pill danger"
            onClick={() => cancel(false)}
          >
            Cancel order
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <dialog ref={dialog} aria-label="Cancel order">
        <h2>Cancel order #{id.slice(0, 8)}?</h2>
        <p>
          {o.items.map((i) => i.quantity + " × " + i.name).join(", ")} ·{" "}
          {money(o.total)}
        </p>
        <div className="actions">
          <button className="button" onClick={() => dialog.current?.close()}>
            Keep order
          </button>
          <button
            className="pill danger"
            disabled={pending || !o.can_cancel}
            onClick={() => cancel(true)}
          >
            Yes, cancel order
          </button>
        </div>
      </dialog>
    </section>
  );
}

export function ReceiptPanel({ id }: { id: string }) {
  const { data } = useQuery({
    queryKey: ["order", id],
    queryFn: () => api<Order>("/orders/" + id),
  });
  if (!data?.order_status) return <p>Checking receipt…</p>;
  return (
    <section className="stack">
      <h2 className="flex items-center gap-3">
        <ShoppingBag />
        Your order
      </h2>
      <b>
        #{id.slice(0, 8)} · {status(data.order_status)}
      </b>
      <hr />
      {data.items.map((line) => (
        <div className="basket-line" key={line.dish_id}>
          <Food name={line.name} />
          <div>
            <b>
              {line.quantity} × {line.name}
            </b>
            <p>{money(line.line_total)}</p>
          </div>
        </div>
      ))}
      <hr />
      <p>Placed {date(data.placed_at)}</p>
      <p>Original estimate · {data.eta_minutes} min</p>
      <h2 className="row">
        Total <span>{money(data.total)}</span>
      </h2>
      <Link to={"/orders/" + id} className="button">
        Open receipt
      </Link>
      <small>Simulated order · No payment</small>
    </section>
  );
}
