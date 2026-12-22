import { Account, ProfilePage, Connections } from "./Account";
import { Orders, OrderPage, ReceiptPanel } from "./Orders";
import { Link, NavLink, useLocation, Routes, Route } from "react-router";
import { useEffect, useRef } from "react";
import {
  Compass,
  MessageCircle,
  MapPin,
  ShoppingBag,
  User,
  X,
} from "lucide-react";
import { Brand } from "../components/Brand";
import { money } from "../lib/money";
import { useGenie, type AccessState } from "./useGenie";
import { Chat, Composer, Timer } from "./Genie";
import { Basket } from "./Basket";
import { Discovery } from "./Discovery";
import "../styles/workspace.css";

export function Workspace({ session }: { session: AccessState }) {
  const g = useGenie(session);
  const { pathname, search } = useLocation();
  const sheet = useRef<HTMLDialogElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  useEffect(() => {
    scroll.current?.scrollTo(0, 0);
    sheet.current?.close();
  }, [pathname, search]);
  if (!session.chat_available)
    return <div className="center">Genie is temporarily unavailable.</div>;
  if (g.failed)
    return (
      <div className="center">
        <button className="button" onClick={g.reload}>
          Refresh verified basket and conversation
        </button>
      </div>
    );
  if (g.loading) return <div className="center">Checking your basket…</div>;
  const cart = g.snapshot.cart;
  const count = cart.items.reduce((a, i) => a + i.quantity, 0);
  const demo = session.account_kind === "demo";
  const info = session.inference_status;
  const receipt =
    g.snapshot.matched_order_id ||
    (pathname.startsWith("/orders/")
      ? pathname.split("/").pop()
      : !count &&
          (pathname === "/orders" ||
            (pathname === "/genie" &&
              g.snapshot.conversation.state === "ORDER_PLACED"))
        ? g.snapshot.order?.order_id
        : null);
  const aside = receipt ? (
    <ReceiptPanel id={receipt} />
  ) : pathname.startsWith("/profile") ? (
    <Account g={g} />
  ) : (
    <Basket g={g} close={() => sheet.current?.close()} />
  );
  return (
    <div className="page workspace">
      <a className="skip" href="#content">
        Skip to workspace
      </a>
      <header>
        <Brand />
        <nav>
          {[
            { to: "/genie", text: "Genie", I: MessageCircle },
            { to: "/explore", text: "Explore", I: Compass },
            { to: "/orders", text: "Orders", I: ShoppingBag },
            { to: "/profile", text: "Profile", I: User },
          ].map(({ to, text, I }) => (
            <NavLink
              key={to}
              to={to}
              className={({ isActive }) =>
                isActive ||
                (to === "/explore" && pathname.startsWith("/restaurants"))
                  ? "active"
                  : ""
              }
            >
              <I />
              {text}
            </NavLink>
          ))}
        </nav>
        <div className="actions">
          <Link className="pill city" to="/profile">
            <MapPin />
            {cart.destination.city}
          </Link>
          <Link aria-label="My account" to="/profile" className="avatar">
            {g.profile.username.slice(0, 1).toUpperCase()}
          </Link>
          <button
            className="icon mobile"
            aria-label={"View basket, " + count + " items"}
            onClick={() => sheet.current?.showModal()}
          >
            <ShoppingBag />
            {count || ""}
          </button>
        </div>
      </header>
      <div className="columns">
        <main id="content">
          <div className="scroll" ref={scroll}>
            <Routes>
              <Route path="/profile" element={<ProfilePage g={g} />} />
              <Route
                path="/profile/connections"
                element={<Connections g={g} />}
              />
              <Route path="/orders" element={<Orders />} />
              <Route path="/orders/:orderId" element={<OrderPage g={g} />} />
              <Route path="/genie" element={<Chat g={g} />} />
              {[
                "/explore",
                "/restaurants/:restaurantId",
                "/restaurants/:restaurantId/dishes/:dishId",
              ].map((path) => (
                <Route
                  key={path}
                  path={path}
                  element={<Discovery key={pathname + search} g={g} />}
                />
              ))}
            </Routes>
          </div>
          <div className="dock">
            {demo && (
              <small>
                Demo ·{" "}
                <Timer until={session.expires_at} offset={session.offset} />{" "}
                left · {session.remaining_inference_turns} AI turns remaining ·
                Sample details only
              </small>
            )}
            {info !== "available" && (
              <small>
                {
                  {
                    restricted:
                      "Guided mode · Use dishes, “cart” or “preview”. Live AI is available in Try Genie.",
                    limited:
                      "AI is taking a short break. Basket controls still work.",
                    exhausted:
                      "AI turns used up. Continue with dishes and basket controls.",
                    unavailable:
                      "AI is offline. Use the menu and basket controls.",
                  }[info]
                }
              </small>
            )}
            {count > 0 && (
              <button
                className="button mobile"
                onClick={() => sheet.current?.showModal()}
              >
                View basket · {money(cart.total)}
              </button>
            )}
            <Composer g={g} />
          </div>
        </main>
        <aside className="panel side">{aside}</aside>
      </div>
      <dialog ref={sheet} className="sheet" aria-label="Your basket">
        <button
          className="icon float-right"
          aria-label="Close basket"
          onClick={() => sheet.current?.close()}
        >
          <X />
        </button>
        <Basket g={g} close={() => sheet.current?.close()} />
      </dialog>
    </div>
  );
}
