import { Link, useNavigate } from "react-router";
import { ShoppingBag, Minus, Plus, Pencil, Trash2 } from "lucide-react";
import { Tiffin, Food } from "../components/Brand";
import { diets, label } from "./Preferences";
import { money, paise, remaining } from "../lib/money";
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
  const hasRequest =
    Object.keys(t.limits).length > 0 || t.filters.min_spice != null;
  const {
    max_total: max,
    strict_total: strict,
    exclude_allergens: excluded,
  } = limits;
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
        <ShoppingBag /> Your basket
      </h2>
      {!c.items.length ? (
        <div className="empty">
          <Tiffin />
          <h3>Your basket is empty</h3>
          <p>Add a dish or ask Genie.</p>
        </div>
      ) : (
        <>
          <h3>{c.restaurant?.name}</h3>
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
      {hasRequest && (
        <>
          <hr />
          <div className="row">
            <h3>Your request</h3>
            <Link aria-label="Change preferences" to="/profile" onClick={close}>
              <Pencil size={18} />
            </Link>
          </div>
        </>
      )}
      {(c.items.length > 0 || hasRequest) && (
        <dl>
          {c.items.length > 0 && (
            <>
              <dt>Delivery</dt>
              <dd>{c.eta_minutes} min</dd>
            </>
          )}
          {hasRequest && (
            <>
              <dt>Diet</dt>
              <dd>{diets[limits.diet]}</dd>
              <dt>Exclude</dt>
              <dd>{excluded.map(label).join(", ") || "None selected"}</dd>
              <dt>Budget</dt>
              <dd>
                {strict ? "Under " : ""}
                {money(max)}
              </dd>
              {limits.max_eta_minutes != null && (
                <>
                  <dt>Time limit</dt>
                  <dd>{limits.max_eta_minutes} min</dd>
                </>
              )}
              {t.filters.min_spice != null && (
                <>
                  <dt>Spice</dt>
                  <dd>At least {t.filters.min_spice}/5</dd>
                </>
              )}
            </>
          )}
        </dl>
      )}
      {c.items.length ? (
        <>
          <progress
            max={Math.max(1, Number(max))}
            value={Number(c.total)}
            aria-label="Basket spend"
          />
          <p>{remaining(c.total, max, strict)}</p>
          <hr />
          <h2 className="row">
            Total <span>{money(c.total)}</span>
          </h2>
          <button
            className="button"
            disabled={disabled}
            onClick={() => {
              close();
              if (
                t.preview &&
                Date.parse(t.preview.expires_at) > Date.now() + g.session.offset
              ) {
                navigate("/genie");
                requestAnimationFrame(() =>
                  document
                    .querySelector(".approval")
                    ?.scrollIntoView({ block: "end" }),
                );
                return;
              }
              void g.send({ message: "preview" }, "Review my order");
            }}
          >
            Review order
          </button>
        </>
      ) : null}
      <small>Genie asks before placing an order. Simulated orders only.</small>
    </div>
  );
}
