import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import { useState, useEffect, useRef } from "react";
import {
  ArrowUpRight,
  Clock,
  Star,
  Plus,
  ArrowLeft,
  ChevronRight,
  SlidersHorizontal,
} from "lucide-react";
import { api, errorText } from "../api/client";
import type {
  Discovery as Results,
  Bound,
  Menu,
  Offer,
  Edit,
} from "../api/contracts";
import { amount, money } from "../lib/money";
import { Food, photo, Mark } from "../components/Brand";
import type { Genie } from "./useGenie";
import { label, diets } from "./Preferences";
import { Stepper, IssueText } from "./Basket";
type Filters = Bound & {
  max_price?: number;
  min_rating?: number;
  min_dish_rating?: number;
  min_spice?: number;
  max_spice?: number;
  cuisine?: string;
};
const filterNames = {
  max_price: "Dish price (₹)",
  max_total: "Basket maximum (₹)",
  max_eta_minutes: "Within minutes",
  min_rating: "Restaurant rating ≥",
  min_dish_rating: "Dish rating ≥",
  min_spice: "Spice ≥",
  max_spice: "Spice ≤",
};
export function Discovery({ g, home = false }: { g: Genie; home?: boolean }) {
  const { cart: c, conversation: t } = g.snapshot;
  const { restaurantId: rid, dishId: did } = useParams();
  const [params] = useSearchParams();
  const replace = params.get("replace"),
    switching = params.has("switch");
  const [text, set] = useState(""),
    [query, search] = useState(""),
    [filter, apply] = useState<Filters>({}),
    [qty, quantity] = useState(1),
    [dishes, tab] = useState(false);
  const [proposed, propose] = useState<Edit>();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const id = setTimeout(() => search(text.trim()), 260);
    return () => clearTimeout(id);
  }, [text]);
  const criteria = {
    ...filter,
    ...(query ? { query } : {}),
    quantity: qty,
    switch: switching,
    replace_dish_id: replace || undefined,
  };
  const result = useQuery({
    queryKey: [
      "catalogue",
      criteria,
      rid,
      c.version,
      g.profile.profile_version,
      t.revision,
    ],
    gcTime: 30000,
    enabled: !g.pending,
    queryFn: ({ signal }) =>
      rid
        ? api<Results>(
            "/restaurants/" +
              rid +
              "/menu?quantity=" +
              qty +
              "&switch=" +
              switching +
              "&query=" +
              encodeURIComponent(query) +
              "&eligible_only=false",
            undefined,
            "GET",
            signal,
          )
        : api<Results>("/restaurants/search", criteria, "POST", signal),
  });
  const groups = result.data?.restaurants ?? [];
  const all = groups.flatMap((r) => r.dishes.map((d) => ({ r, d })));
  const selected = all.find(({ d }) => d.dish_id === did);
  const disabled =
    g.busy ||
    result.isFetching ||
    t.recovery_required ||
    result.data?.version !== c.version;
  function add(d: Offer) {
    if (disabled || d.issue) return;
    const edit: Edit = {
      operation: switching ? "switch" : replace ? "replace" : "add",
      dish_id: d.dish_id,
      expected_version: c.version,
      quantity: qty,
      replace_dish_id: replace || undefined,
      max_total: filter.max_total,
      max_eta_minutes: filter.max_eta_minutes,
    };
    if (switching || replace) {
      propose(edit);
      dialog.current?.showModal();
      return;
    }
    void g.send({ basket_edit: edit }, "Add " + qty + " × " + d.name);
  }
  function plus(d: Offer) {
    return (
      <button
        className="icon orange"
        aria-label={"Add " + d.name}
        disabled={disabled || !!d.issue}
        onClick={() => add(d)}
      >
        <Plus />
      </button>
    );
  }
  const route = (r: Menu, d?: Offer) =>
    "/restaurants/" +
    r.restaurant_id +
    (d ? "/dishes/" + d.dish_id : "") +
    (switching ? "?switch" : "");
  const status = result.error ? (
    <p role="alert">{errorText(result.error)}</p>
  ) : result.isPending ? (
    <p role="status">Checking nearby menus…</p>
  ) : !groups.length || (!all.length && !did) ? (
    <p className="notice">
      No matches under your current restrictions. Try another search, review
      your filters or switch restaurants.
    </p>
  ) : null;
  if (home) {
    const ready = all.filter(({ d }) => !d.issue && d.basket_eta_minutes <= 30);
    const seen = new Set<string>(),
      restaurants = new Set<string>();
    const ranked = ready.sort(
      (a, b) => Number(!!photo(b.d.name)) - Number(!!photo(a.d.name)),
    );
    const distinct = ranked.filter(({ r }) => {
      if (restaurants.has(r.restaurant_id)) return false;
      restaurants.add(r.restaurant_id);
      return true;
    });
    const choices = [...distinct, ...ranked]
      .filter(({ d }) => {
        const key = photo(d.name) || d.name;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      })
      .slice(0, 3);
    const prompts =
      g.session.live_inference_allowed &&
      g.session.inference_status === "available"
        ? ["Something spicy under ₹300", "A light Jain lunch"]
        : ["Show my cart", "Something nice"];
    return (
      <div className="home stack">
        <div>
          <b className="flex items-center gap-2">
            <Mark />
            Genie
          </b>
          <h1>
            What sounds good
            {g.session.account_kind === "demo" ? "" : ", " + g.profile.username}
            ?
          </h1>
          <p>
            {diets[g.snapshot.effective_limits.diet]} · {c.destination.city} ·{" "}
            {g.snapshot.effective_limits.exclude_allergens.length
              ? "Excluding " +
                g.snapshot.effective_limits.exclude_allergens
                  .map(label)
                  .join(", ")
              : "No saved exclusions"}
          </p>
        </div>
        <div className="chips">
          {[
            "All",
            "South Indian",
            "North Indian",
            "Street Food",
            "Desserts",
            "Chinese",
          ].map((k) => (
            <button
              key={k}
              className={
                "pill " + ((filter.cuisine || "All") === k ? "active" : "")
              }
              onClick={() => apply(k === "All" ? {} : { cuisine: k })}
            >
              {k}
            </button>
          ))}
        </div>
        <section>
          <div className="row mb-3">
            <h2>Ready in 30 min</h2>
            <Link className="accent" to="/explore">
              Explore all <ArrowUpRight size={17} />
            </Link>
          </div>
          {status ||
            (!choices.length ? (
              <p className="notice">
                No eligible dishes within 30 minutes. Explore other delivery
                times.
              </p>
            ) : (
              <div className="tiles">
                {choices.map(({ r, d }) => (
                  <article className="tile" key={d.dish_id}>
                    <Link to={route(r, d)}>
                      <Food name={d.name} />
                      <div>
                        <b>{d.name}</b>
                        <p>{r.name}</p>
                        <small>
                          <Star /> {d.rating} · <Clock /> {d.basket_eta_minutes}{" "}
                          min
                        </small>
                      </div>
                    </Link>
                    <div className="row">
                      <strong>{money(d.unit_price)}</strong>
                      {plus(d)}
                    </div>
                  </article>
                ))}
              </div>
            ))}
        </section>
        <section>
          <h3>Ask Genie</h3>
          <div className="prompts">
            {prompts.map((s) => (
              <button
                key={s}
                className="pill"
                onClick={() => {
                  g.setDraft(s);
                  document.getElementById("composer")?.focus();
                }}
              >
                {s}
              </button>
            ))}
          </div>
        </section>
      </div>
    );
  }
  const restaurant = groups[0];
  return (
    <div className="stack">
      {rid ? (
        <Link
          className="accent"
          to={
            did
              ? "/restaurants/" + rid + (switching ? "?switch" : "")
              : "/explore"
          }
        >
          <ArrowLeft size={18} />
          {did ? restaurant?.name : "All restaurants"}
        </Link>
      ) : (
        <b className="flex items-center gap-2">
          <Mark />
          Explore
        </b>
      )}
      {!did && (
        <>
          <h1>
            {rid
              ? restaurant?.name
              : replace
                ? "Choose a replacement"
                : "Explore " + c.destination.city}
          </h1>
          {rid && restaurant && (
            <p>
              {restaurant.cuisine} · {restaurant.rating} rating ·{" "}
              {restaurant.is_open ? "Open" : "Closed"} · {restaurant.open_hours}
            </p>
          )}
          <input
            className="search"
            aria-label="Search"
            placeholder={rid ? "Search this menu" : "Find a dish or restaurant"}
            maxLength={100}
            value={text}
            onChange={(e) => set(e.target.value)}
          />
          {!rid && (
            <>
              <div className="actions">
                {!replace && (
                  <button
                    className={"pill " + (!dishes ? "active" : "")}
                    onClick={() => tab(false)}
                  >
                    Restaurants
                  </button>
                )}
                <button
                  className={"pill " + (dishes || replace ? "active" : "")}
                  onClick={() => tab(true)}
                >
                  Dishes
                </button>
                {c.items.length > 0 && (
                  <Link
                    className="pill"
                    to={switching ? "/explore" : "/explore?switch"}
                  >
                    {switching ? "Stay with basket" : "Switch restaurant"}
                  </Link>
                )}
              </div>
              <details className="card">
                <summary>
                  <SlidersHorizontal size={17} /> Filters{" "}
                  {Object.keys(filter).length
                    ? " · " + Object.keys(filter).length
                    : ""}
                </summary>
                <form
                  className="filters"
                  onReset={() => apply({})}
                  onSubmit={(e) => {
                    e.preventDefault();
                    const data = new FormData(e.currentTarget);
                    const f: Filters = {};
                    for (const key of Object.keys(
                      filterNames,
                    ) as (keyof typeof filterNames)[]) {
                      const v = String(data.get(key));
                      if (v) f[key] = amount(v);
                    }
                    if (data.get("cuisine"))
                      f.cuisine = String(data.get("cuisine"));
                    apply(f);
                  }}
                >
                  <label>
                    Cuisine
                    <input name="cuisine" maxLength={100} />
                  </label>
                  {Object.entries(filterNames).map(([k, v]) => (
                    <label key={k}>
                      {v}
                      <input
                        type="number"
                        name={k}
                        min="0"
                        max={
                          k.includes("spice") || k.includes("rating")
                            ? 5
                            : k.includes("minutes")
                              ? 1440
                              : 9999999
                        }
                        step={
                          k.includes("minutes") || k.includes("spice")
                            ? 1
                            : 0.01
                        }
                      />
                    </label>
                  ))}
                  <button className="button">Apply filters</button>
                  <button type="reset" className="pill">
                    Clear filters
                  </button>
                </form>
              </details>
            </>
          )}
          <p>
            {diets[g.snapshot.effective_limits.diet]} ·{" "}
            {g.snapshot.effective_limits.exclude_allergens.length
              ? "Excluding " +
                g.snapshot.effective_limits.exclude_allergens
                  .map(label)
                  .join(", ")
              : "Check each dish’s listed allergens"}
          </p>
        </>
      )}
      {switching && (
        <p className="notice">
          Switching replaces every item in this basket. You’ll review before
          switching.
        </p>
      )}
      {status}
      {did && selected && (
        <article className="card stack detail">
          <div className="row">
            <Food name={selected.d.name} />
            <div>
              <h2>{selected.d.name}</h2>
              <h2>{money(selected.d.unit_price)}</h2>
              <p>
                {selected.d.rating} rating · {selected.d.eta_minutes} min
              </p>
            </div>
          </div>
          <hr />
          <b>
            {diets[selected.d.veg_type] || selected.d.veg_type} · Spice{" "}
            {selected.d.spice_level}/5{" "}
            {selected.d.jain_friendly && " · Jain friendly"}
          </b>
          <p>
            Allergens ·{" "}
            {selected.d.allergens.map(label).join(", ") || "None listed"}.
            Cross-contact information is unavailable.
          </p>
          {selected.d.issue ? (
            <IssueText issue={{ status: selected.d.issue }} />
          ) : (
            <p>
              Basket after adding · {money(selected.d.basket_total)} ·{" "}
              {selected.d.basket_eta_minutes} min
            </p>
          )}
          <div className="actions">
            <Stepper value={qty} name={selected.d.name} change={quantity} />
            <button
              disabled={disabled || !!selected.d.issue}
              className="button orange"
              onClick={() => add(selected.d)}
            >
              {switching ? "Review switch" : "Add to basket"}
            </button>
          </div>
        </article>
      )}
      {did && !selected && !status && <p>Dish unavailable.</p>}
      {!rid &&
        !dishes &&
        !replace &&
        !Object.keys(filter).length &&
        groups.map((r) => {
          const d = r.dishes.find((x) => photo(x.name)) || r.dishes[0];
          return (
            d && (
              <Link
                key={r.restaurant_id}
                className="card listing"
                to={route(r)}
              >
                <Food name={d.name} />
                <div>
                  <h3>{r.name}</h3>
                  <p>
                    {r.cuisine} · {r.rating} rating
                  </p>
                  <p>
                    {d.name} · {money(d.unit_price)} · {d.basket_eta_minutes}{" "}
                    min
                  </p>
                </div>
                <ChevronRight />
              </Link>
            )
          );
        })}
      {!did &&
        (rid || dishes || replace || !!Object.keys(filter).length) &&
        all.map(({ d, r }) => (
          <article className="card listing" key={d.dish_id}>
            <Food name={d.name} />
            <div>
              {replace || Object.keys(filter).length ? (
                <b>{d.name}</b>
              ) : (
                <Link to={route(r, d)}>
                  <h3>{d.name}</h3>
                </Link>
              )}
              <p>
                {r.name} · {money(d.unit_price)} · {d.basket_eta_minutes} min ·
                Spice {d.spice_level}/5
              </p>
              <small>
                {d.allergens.map(label).join(", ") || "No allergens listed"}
              </small>
              {d.issue && <IssueText issue={{ status: d.issue }} />}
            </div>
            {plus(d)}
          </article>
        ))}
      <dialog ref={dialog} aria-label="Confirm basket change">
        <h2>
          {switching ? "Replace your whole basket?" : "Replace this dish?"}
        </h2>
        <p>
          {c.items.find((i) => i.dish_id === replace)?.name ||
            c.restaurant?.name}{" "}
          → {all.find((i) => i.d.dish_id === proposed?.dish_id)?.d.name}
        </p>
        <div className="actions">
          <button className="pill" onClick={() => dialog.current?.close()}>
            Keep basket
          </button>
          <button
            className="button"
            disabled={disabled}
            onClick={() => {
              if (proposed)
                void g.send(
                  { basket_edit: proposed },
                  switching ? "Switch restaurant" : "Replace dish",
                );
              dialog.current?.close();
            }}
          >
            Confirm change
          </button>
        </div>
      </dialog>
    </div>
  );
}
