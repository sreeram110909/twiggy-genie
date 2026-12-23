import { Account, ProfilePage, Connections } from "./Account";
import { Orders, OrderPage, ReceiptPanel } from "./Orders";
import { Link, NavLink, useLocation, Routes, Route } from "react-router";
import { useEffect, useRef } from "react";
import {
  Compass,
  MessageCircle,
  MapPin,
  ShoppingBag,
  SlidersHorizontal,
  ReceiptText,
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
  const swipe = useRef<number | null>(null);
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
  const credits = session.remaining_inference_turns;
  const isChat = pathname === "/genie";
  const isProfile = pathname.startsWith("/profile");
  const address = g.profile.addresses.find((a) => a.is_default);
  const creditLabel =
    info === "restricted"
      ? "Guided mode"
      : info === "unavailable"
        ? "AI unavailable"
        : credits + (credits === 1 ? " AI credit left" : " AI credits left");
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
        <nav aria-label="Main navigation">
          {[
            { to: "/genie", text: "Genie chat", I: MessageCircle },
            { to: "/explore", text: "Explore", I: Compass },
            { to: "/orders", text: "Orders", I: ReceiptText },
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
            {address?.label} · {cart.destination.city}
          </Link>
          <Link
            aria-label="Profile"
            aria-current={isProfile ? "page" : undefined}
            to="/profile"
            className="avatar"
          >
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
        <main id="content" className={isChat ? "chat-stage" : ""}>
          {isChat && (
            <div className="chatbar row">
              <div className="credit">
                <i className={info === "available" ? "" : "muted"} />
                <span>{creditLabel}</span>
                {demo && (
                  <small>
                    Demo ·{" "}
                    <Timer until={session.expires_at} offset={session.offset} />
                  </small>
                )}
              </div>
              <Link className="pill" to="/profile">
                <SlidersHorizontal size={16} />
                Preferences
              </Link>
            </div>
          )}
          {!isChat && g.error && <p role="alert">{g.error}</p>}
          {!isChat && g.snapshot.conversation.recovery_required && (
            <Link className="notice" to="/genie">
              Check your interrupted request in Genie
            </Link>
          )}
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
            {count > 0 && (
              <button
                className="button mobile"
                onClick={() => sheet.current?.showModal()}
              >
                {count} {count === 1 ? "item" : "items"} · {money(cart.total)}{" "}
                <span>View cart →</span>
              </button>
            )}
            {isChat && (
              <>
                {info === "limited" && session.next_eligible_at && (
                  <div className="notice">
                    Next AI turn in{" "}
                    <Timer
                      until={session.next_eligible_at}
                      offset={session.offset}
                    />{" "}
                    ·{" "}
                    <Link className="link" to="/explore">
                      Explore menu
                    </Link>
                  </div>
                )}
                {(info === "exhausted" || info === "unavailable") && (
                  <section className="empty-credit row">
                    <Compass />
                    <div className="grow">
                      <b>
                        {info === "exhausted"
                          ? "You’ve used your AI credits"
                          : "AI is unavailable"}
                      </b>
                      <p>Ask for desserts or order in Explore without AI.</p>
                    </div>
                    <Link className="button orange" to="/explore">
                      Explore menu
                    </Link>
                  </section>
                )}
                <Composer g={g} />
              </>
            )}
          </div>
        </main>
        <aside className="panel side">{aside}</aside>
      </div>
      <dialog
        ref={sheet}
        className="sheet"
        aria-label="Your basket"
        onTouchStart={(e) => {
          swipe.current =
            e.currentTarget.scrollTop === 0 && e.touches.length === 1
              ? e.touches[0].clientY
              : null;
        }}
        onTouchEnd={(e) => {
          if (
            swipe.current !== null &&
            e.changedTouches[0].clientY - swipe.current > 96 &&
            !e.currentTarget.scrollTop
          )
            e.currentTarget.close();
          swipe.current = null;
        }}
      >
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
