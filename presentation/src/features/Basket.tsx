import { Link, useNavigate } from "react-router";
import {
  ShoppingBasket,
  ShoppingBag,
  Compass,
  Minus,
  Plus,
  Trash2,
} from "lucide-react";
import { Food } from "../components/Brand";
import { label } from "./Preferences";
import { money, remaining } from "../lib/money";
import type { Genie } from "./useGenie";
import type { Issue, Line } from "../api/contracts";
export function IssueText({ issue }: { issue: Issue }) {
  if (
    issue.status === "budget_exceeded" &&
    issue.minimum_reduction &&
    issue.attempted_total
  )
    return (
      <p role="alert">
        That would cost {money(issue.attempted_total)}. Reduce the total by at
        least {money(issue.minimum_reduction)}.
      </p>
    );
  const reasons: Record<string, string> = {
    allergen_conflict:
      "An excluded allergen is listed. Choose a different dish.",
    diet_conflict: "This conflicts with your diet.",
    restaurant_mismatch: "Switching restaurants replaces the entire basket.",
    restaurant_closed: "This restaurant is closed.",
    eta_exceeded: "Delivery would exceed your time limit.",
    invalid_quantity: "Choose a smaller quantity.",
    stale_cart: "Basket changed. Review the latest version.",
  };
  return (
    <p role="alert">
      {reasons[issue.status] || "Check the basket and your restrictions."}
    </p>
  );
}
export function Stepper({
  value,
  change,
  disabled = false,
  name,
  remove = false,
}: {
  value: number;
  change: (v: number) => void;
  disabled?: boolean;
  name: string;
  remove?: boolean;
}) {
  return (
    <div className="stepper">
      <button
        aria-label={(value === 1 && remove ? "Remove " : "Decrease ") + name}
        disabled={disabled || (!remove && value === 1)}
        onClick={() => change(value - 1)}
      >
        {value === 1 && remove ? <Trash2 /> : <Minus />}
      </button>
      <b>{value}</b>
      <button
        aria-label={"Increase " + name}
        disabled={disabled || value >= 99}
        onClick={() => change(value + 1)}
      >
        <Plus />
      </button>
    </div>
  );
}
export function Basket({ g, close }: { g: Genie; close: () => void }) {
  const { cart: c, conversation: t } = g.snapshot;
  const limits = g.snapshot.effective_limits;
  const { max_total: max, strict_total: strict } = limits;
  const navigate = useNavigate();
  const disabled = g.busy || t.recovery_required;
  function quantity(line: Line, value: number) {
    close();
    void g.send(
      {
        basket_edit: {
          dish_id: line.dish_id,
          expected_version: c.version,
          ...(value
            ? { operation: "set", quantity: value }
            : { operation: "remove" }),
        },
      },
      value ? "Make it " + value : "Remove " + line.name,
    );
  }
  return (
    <div className="basket stack">
      <h2 className="flex items-center gap-3">
        <ShoppingBag /> Your cart{" "}
        <span className="num">
          {c.items.reduce((n, item) => n + item.quantity, 0)}
        </span>
      </h2>
      {!c.items.length ? (
        <div className="empty">
          <span className="art">
            <ShoppingBasket size={50} strokeWidth={1.25} />
          </span>
          <h3>Your cart is empty</h3>
          <p>Ask Genie for a suggestion or pick a dish from Explore.</p>
          <Link className="button" to="/explore" onClick={close}>
            <Compass size={18} /> Explore menu
          </Link>
        </div>
      ) : (
        <>
          <div className="row restaurant">
            <h3>{c.restaurant?.name}</h3>
            <small>{c.eta_minutes} min</small>
          </div>
          {c.items.map((line) => (
            <div key={line.dish_id} className="basket-line">
              <Food name={line.name} />
              <div>
                <b>{line.name}</b>
                <div className="row">
                  <span>{money(line.line_total)}</span>
                  <Stepper
                    remove
                    name={line.name}
                    disabled={disabled}
                    value={line.quantity}
                    change={(v) => quantity(line, v)}
                  />
                </div>
                <small>
                  {line.allergens.length
                    ? "Contains " + line.allergens.map(label).join(", ")
                    : "No allergens listed"}
                </small>
                <Link
                  to={"/explore?replace=" + line.dish_id}
                  className="link"
                  onClick={close}
                >
                  Replace
                </Link>
              </div>
            </div>
          ))}
          {c.issues.map((issue, i) => (
            <IssueText key={i} issue={issue} />
          ))}
        </>
      )}
      {c.items.length > 0 && (
        <dl>
          <dt>Delivery</dt>
          <dd>{c.eta_minutes} min</dd>
        </dl>
      )}
      {c.items.length ? (
        <>
          <h2 className="row total">
            Total <span>{money(c.total)}</span>
          </h2>
          <div className="budget">
            <div className="row">
              <b>{remaining(c.total, max, strict)}</b>
              <span>
                {strict ? "Under " : ""}
                {money(max)} limit
              </span>
            </div>
            <progress
              max={Math.max(1, Number(max))}
              value={Number(c.total)}
              aria-label="Basket spend"
            />
          </div>
          <button
            className="button orange checkout"
            disabled={disabled}
            onClick={() => {
              close();
              if (
                t.preview &&
                Date.parse(t.preview.expires_at) > Date.now() + g.session.offset
              ) {
                g.setReview(true);
                navigate("/genie");
                return;
              }
              void g.send({ message: "preview" }, "Review my order");
            }}
          >
            Review order
          </button>
        </>
      ) : null}
      {c.items.length > 0 && (
        <small className="lock">
          You’ll confirm before ordering · Simulation only
        </small>
      )}
    </div>
  );
}
