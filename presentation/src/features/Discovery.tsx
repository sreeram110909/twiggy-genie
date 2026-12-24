import { useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router";
import { useState, useEffect, useRef } from "react";
import {
  Search,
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
import { DishPicture } from "./DishPicture";
import { Food, photo } from "../components/Brand";
import type { Genie } from "./useGenie";
import { label, diets, menus } from "./Preferences";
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
export function Discovery({ g }: { g: Genie }) {
  const { cart: c, conversation: t } = g.snapshot;
  const { restaurantId: rid, dishId: did } = useParams();
  const [params] = useSearchParams();
  const replace = params.get("replace"),
    switching = params.has("switch");
  const [text, set] = useState(""),
    [query, search] = useState(""),
    [filter, apply] = useState<Filters>({}),
    [qty, quantity] = useState(1),
    [dishes, tab] = useState(true),
    [limit, show] = useState(18);
  const [quick, choose] = useState("All");
  const [filterError, showError] = useState("");
  useEffect(() => {
    show(18);
  }, [query, filter, quick]);
  const [proposed, propose] = useState<Edit>();
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const id = setTimeout(() => search(text.trim()), 260);
    return () => clearTimeout(id);
  }, [text]);
  const criteria = {
    ...filter,
    ...(quick === "Under ₹100"
      ? { max_price: Math.min(filter.max_price ?? 100, 99.99) }
      : {}),
    ...(quick === "Spicy"
      ? { min_spice: Math.max(filter.min_spice ?? 0, 4) }
      : {}),
    ...(quick === "In 20 min"
      ? { max_eta_minutes: Math.min(filter.max_eta_minutes ?? 20, 20) }
      : {}),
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
  const matches = (raw: string, text: string) =>
    raw
      .toLowerCase()
      .split(",")
      .some((word) => word.trim() && text.includes(word.trim()));
  const seen = new Set<string>();
  const ranked = all
    .map(({ r, d }) => {
      const text = (d.name + " " + r.cuisine).toLowerCase();
      const score =
        (matches(g.profile.taste.dislikes, text)
          ? -20
          : matches(g.profile.taste.likes, text)
            ? 20
            : 0) -
        (g.profile.taste.spice ? Math.abs(d.spice_level - Number(g.profile.taste.spice)) : 0);
      const key = d.name.split(" (")[0];
      const fresh = !seen.has(key);
      seen.add(key);
      return { r, d, score, fresh, hasPhoto: !!photo(d.name) };
    })
    .sort(
      (a, b) =>
        b.score - a.score ||
        Number(b.hasPhoto) - Number(a.hasPhoto) ||
        Number(b.fresh) - Number(a.fresh) ||
        a.d.basket_eta_minutes - b.d.basket_eta_minutes,
    );
  const selected = all.find(({ d }) => d.dish_id === did);
  const disabled =
    g.busy ||
    result.isFetching ||
    text.trim() !== query ||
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
      max_eta_minutes: criteria.max_eta_minutes,
    };
    if (switching || replace) {
      propose(edit);
      dialog.current?.showModal();
      return;
    }
    void g.send({ basket_edit: edit }, "Add " + qty + " × " + d.name);
  }
  function plus(d: Offer) {
    const item = c.items.find((i) => i.dish_id === d.dish_id);
    if (item && !replace && !switching)
      return (
        <Stepper
          remove
          value={item.quantity}
          name={item.name}
          disabled={disabled}
          change={(n) => {
            if (n > item.quantity) {
              add(d);
              return;
            }
            void g.send(
              {
                basket_edit: {
                  operation: n ? "set" : "remove",
                  quantity: n || undefined,
                  dish_id: item.dish_id,
                  expected_version: c.version,
                },
              },
              "Update " + item.name,
            );
          }}
        />
      );
    return (
      <button
        className="button orange"
        aria-label={"Add " + d.name}
        disabled={disabled || !!d.issue}
        onClick={() => add(d)}
      >
        <Plus size={16} /> Add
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
  const restaurant = groups[0];
  return (
    <div className="stack discovery">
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
      ) : null}
      {!did && (
        <>
          <div className="row browse-head">
            <h1>
              {rid
                ? restaurant?.name
                : replace
                  ? "Choose a replacement"
                  : "Explore"}
            </h1>
            <div className="search-box">
              <Search size={17} />{" "}
              <input
                className="search"
                aria-label="Search"
                placeholder={
                  rid ? "Search this menu" : "Search dishes or restaurants"
                }
                maxLength={100}
                value={text}
                onChange={(e) => set(e.target.value)}
              />
            </div>
          </div>
          {rid && restaurant && (
            <p>
              {restaurant.cuisine} · {restaurant.rating} rating ·{" "}
              {restaurant.is_open ? "Open" : "Closed"} · {restaurant.open_hours}
            </p>
          )}
          <div className="limits row">
            <span>
              {g.session.live_inference_allowed
                ? g.session.remaining_inference_turns +
                  (g.session.remaining_inference_turns === 1
                    ? " AI credit"
                    : " AI credits") +
                  " left · "
                : ""}
              Manual ordering uses no credits
            </span>
            <Link to="/profile">
              {menus[g.snapshot.effective_limits.diet]} ·{" "}
              {g.snapshot.effective_limits.exclude_allergens.length
                ? "Excluding " +
                  g.snapshot.effective_limits.exclude_allergens
                    .map(label)
                    .join(", ")
                : "Check listed allergens"}
            </Link>
          </div>
          {!rid && (
            <>
              <div className="filter-row">
                <div className="actions quick">
                  {["All", "Under ₹100", "Spicy", "In 20 min"].map((name) => (
                    <button
                      className={
                        "pill " + (quick === name && dishes ? "active" : "")
                      }
                      key={name}
                      aria-pressed={quick === name && dishes}
                      onClick={() => {
                        tab(true);
                        choose(name);
                      }}
                    >
                      {name}
                    </button>
                  ))}
                  {!replace && !Object.keys(filter).length && (
                    <button
                      className={"pill " + (!dishes ? "active" : "")}
                      onClick={() => {
                        choose("All");
                        tab(false);
                      }}
                    >
                      Restaurants
                    </button>
                  )}
                  {c.items.length > 0 && (
                    <Link
                      className="pill"
                      to={switching ? "/explore" : "/explore?switch"}
                    >
                      {switching ? "Stay with basket" : "Switch restaurant"}
                    </Link>
                  )}
                </div>
                <details className="filter-panel">
                  <summary>
                    <SlidersHorizontal size={17} /> Filters{" "}
                    {Object.keys(filter).length
                      ? " · " + Object.keys(filter).length
                      : ""}
                  </summary>
                  <form
                    className="filters"
                    onReset={() => {
                      apply({});
                      choose("All");
                      showError("");
                    }}
                    onSubmit={(e) => {
                      e.preventDefault();
                      const data = new FormData(e.currentTarget);
                      const f: Filters = {};
                      try {
                        for (const key of Object.keys(
                          filterNames,
                        ) as (keyof typeof filterNames)[]) {
                          const v = String(data.get(key));
                          if (v) f[key] = amount(v);
                        }
                        if (data.get("cuisine"))
                          f.cuisine = String(data.get("cuisine"));
                        apply(f);
                        tab(true);
                        showError("");
                        e.currentTarget
                          .closest("details")
                          ?.removeAttribute("open");
                      } catch {
                        showError(
                          "Enter a valid amount with up to two decimal places.",
                        );
                      }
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
                    {filterError && <p role="alert">{filterError}</p>}
                    <button className="button">Apply filters</button>
                    <button type="reset" className="pill">
                      Clear filters
                    </button>
                  </form>
                </details>
              </div>
            </>
          )}
        </>
      )}
      {switching && (
        <p className="notice">
          Switching replaces every item in this basket. You’ll review before
          switching.
        </p>
      )}
      {g.pending && <p role="status">{g.pending}…</p>}
      {!g.pending && g.history.get(t.revision)?.trace.issue && (
        <IssueText issue={g.history.get(t.revision)!.trace.issue!} />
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
      {!did && (rid || dishes || replace || !!Object.keys(filter).length) && (
        <>
          <div className="dish-grid">
            {ranked.slice(0, limit).map(({ d, r }) => (
              <article className="dish tile" key={d.dish_id}>
                <DishPicture d={d} />
                <div className="caption">
                  <h3>
                    <span
                      className={"veg " + d.veg_type}
                      aria-label={diets[d.veg_type] || d.veg_type}
                      role="img"
                    />
                    {replace ||
                    Object.keys(filter).length ||
                    quick !== "All" ? (
                      d.name
                    ) : (
                      <Link to={route(r, d)}>{d.name}</Link>
                    )}
                  </h3>
                  <small>
                    {r.name} · {diets[d.veg_type] || d.veg_type} · Spice{" "}
                    {d.spice_level}/5
                  </small>
                  <p>
                    {d.allergens.length
                      ? "Contains " + d.allergens.map(label).join(", ")
                      : "No allergens listed"}
                  </p>
                  {d.issue && <IssueText issue={{ status: d.issue }} />}
                  <div className="row">
                    <strong>{money(d.unit_price)}</strong>
                    {plus(d)}
                  </div>
                </div>
              </article>
            ))}
          </div>
          {ranked.length > limit && (
            <button className="pill" onClick={() => show(limit + 18)}>
              Show more dishes
            </button>
          )}
        </>
      )}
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
