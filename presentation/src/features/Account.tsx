import { useState, useEffect, useRef } from "react";
import { Link } from "react-router";
import { ChevronRight, LogOut, Plug, KeyRound } from "lucide-react";
import { api, errorText } from "../api/client";
import {
  addressData,
  prefData,
  Location,
  PreferencesFields,
} from "./Preferences";
import type { Genie } from "./useGenie";
import { money } from "../lib/money";
import { Credits } from "../components/Brand";

export function Account({ g }: { g: Genie }) {
  const [error, report] = useState("");
  return (
    <div className="stack">
      <h2>Your account</h2>
      <h3>{g.profile.username}</h3>
      <hr />
      <b>
        {g.session.account_kind === "demo"
          ? "Temporary demo"
          : "Registered account"}
      </b>
      <p>
        {g.session.live_inference_allowed
          ? g.session.remaining_inference_turns +
            (g.session.remaining_inference_turns === 1
              ? " AI credit left."
              : " AI credits left.")
          : "Try “show desserts” in Genie or order manually in Explore."}
      </p>
      {g.session.can_manage_mcp_tokens && (
        <Link className="row" to="/profile/connections">
          <Plug />
          Connect an assistant
          <ChevronRight />
        </Link>
      )}
      <hr />
      <button
        className="flex items-center gap-3"
        onClick={async () => {
          try {
            await api("/auth/logout", {});
            window.dispatchEvent(new Event("signed-out"));
          } catch (e) {
            report(errorText(e));
          }
        }}
      >
        <LogOut />
        Sign out
      </button>
      {error && <p role="alert">{error}</p>}
      <Credits />
    </div>
  );
}

export function ProfilePage({ g }: { g: Genie }) {
  const [error, report] = useState(""),
    [saved, done] = useState(""),
    [pending, busy] = useState(false);
  const [address, select] = useState<string>();
  const [savingPreferences, setPreferencesTarget] = useState(false);
  const feedback = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    if (!pending && (saved || error))
      feedback.current?.scrollIntoView({ block: "nearest" });
  }, [pending, saved, error]);
  function clearFeedback() {
    report("");
    done("");
  }
  const current = g.profile.addresses.find((a) => a.id === address);
  async function save(path: string, body: () => unknown, method = "PATCH") {
    busy(true);
    setPreferencesTarget(path === "/profile");
    clearFeedback();
    try {
      await api(path, body(), method);
      await g.reload();
      if (path === "/profile") g.setTaste(undefined);
      select(undefined);
      done("Saved. Review your basket with your updated preferences.");
    } catch (e) {
      report(
        e instanceof Error && e.message.startsWith("Enter ")
          ? e.message
          : errorText(e),
      );
    } finally {
      busy(false);
    }
  }
  const result = !pending && (error || saved) && (
    <p ref={feedback} role={error ? "alert" : "status"} className={error ? undefined : "notice"}>
      {error || saved}
    </p>
  );
  const locked = pending || g.busy || g.snapshot.conversation.recovery_required;
  return (
    <div className="stack">
      <h1>Profile</h1>
      {g.session.account_kind === "demo" && (
        <p className="notice">
          Use sample details only. This profile belongs to your temporary
          session.
        </p>
      )}
      <section className="card stack">
        <h2>Delivery address</h2>
        {g.profile.addresses.map((a) => (
          <div key={a.id} className="row flex-wrap">
            <div>
              <b>
                {a.label} · {a.city}
              </b>
              <p>{a.address_text}</p>
            </div>
            <div className="actions">
              {a.is_default ? (
                <b>Default</b>
              ) : (
                <button
                  className="pill"
                  disabled={locked}
                  onClick={() =>
                    save("/addresses/" + a.id, () => ({ is_default: true }))
                  }
                >
                  Set default
                </button>
              )}
              <button className="pill" onClick={() => select(a.id)}>
                Edit
              </button>
            </div>
          </div>
        ))}
        {address ? (
          <form
            key={address}
            onSubmit={(e) => {
              e.preventDefault();
              const form = new FormData(e.currentTarget);
              void save(
                "/addresses" + (current ? "/" + current.id : ""),
                () => ({ ...addressData(form), is_default: true }),
                current ? "PATCH" : "POST",
              );
            }}
          >
            <Location address={current} />
            <div className="actions">
              <button className="button" disabled={locked}>
                Save as default
              </button>
              <button type="button" onClick={() => select(undefined)}>
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <button className="link self-start" onClick={() => select("new")}>
            Add address
          </button>
        )}
        {!savingPreferences && result}
      </section>
      <form
        className="card"
        onChange={clearFeedback}
        key={g.profile.profile_version}
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          void save("/profile", () => ({
            ...prefData(form),
            ...(g.draftTaste && { taste: g.draftTaste }),
          }));
        }}
      >
        <PreferencesFields profile={g.profile} disabled={pending} />
        {Object.keys(g.snapshot.conversation.limits).length > 0 && (
          <small>
            Current order · {g.snapshot.effective_limits.strict_total ? "Under " : "Up to "}
            {money(g.snapshot.effective_limits.max_total)}
            {g.snapshot.effective_limits.max_eta_minutes != null &&
              " · Within " + g.snapshot.effective_limits.max_eta_minutes + " min"}
          </small>
        )}
        <button className="button self-start" disabled={locked}>
          {pending && savingPreferences ? "Saving…" : "Save changes"}
        </button>
        {savingPreferences && result}
      </form>
      <section className="card stack" onChange={clearFeedback}>
        <h2>Explore preferences</h2>
        <p>
          Use Save changes above to keep your ranking preferences for Explore
          and Genie. Diet and allergy checks always apply.
        </p>
        <label>
          Likes
          <input
            disabled={locked}
            maxLength={100}
            placeholder="Dishes or cuisines, separated by commas"
            value={g.taste.likes}
            onChange={(e) => g.setTaste({ ...g.taste, likes: e.target.value })}
          />
        </label>
        <label>
          Dislikes
          <input
            maxLength={100}
            disabled={locked}
            placeholder="Dish names to show last"
            value={g.taste.dislikes}
            onChange={(e) =>
              g.setTaste({ ...g.taste, dislikes: e.target.value })
            }
          />
        </label>
        <label>
          Preferred spice
          <select
            disabled={locked}
            value={g.taste.spice}
            onChange={(e) => g.setTaste({ ...g.taste, spice: e.target.value })}
          >
            <option value="">No preference</option>
            {[1, 2, 3, 4, 5].map((level) => (
              <option key={level} value={level}>
                {level} / 5
              </option>
            ))}
          </select>
        </label>
        <Link className="pill self-start" to="/explore">
          Explore menu
        </Link>
      </section>
      <section className="card small-account">
        <Account g={g} />
      </section>
    </div>
  );
}
export function Connections({ g }: { g: Genie }) {
  const [raw, show] = useState(""),
    [id, setId] = useState(""),
    [pending, busy] = useState(false),
    [error, report] = useState(""),
    [result, done] = useState("");
  useEffect(() => {
    const clear = () => {
      if (document.hidden) show("");
    };
    document.addEventListener("visibilitychange", clear);
    const timeout = setTimeout(() => show(""), 60000);
    return () => {
      clearTimeout(timeout);
      document.removeEventListener("visibilitychange", clear);
    };
  }, [raw]);
  async function change(issue: boolean) {
    busy(true);
    report("");
    done("");
    try {
      if (issue) {
        const credential = await api<{ token: string; token_id: string }>(
          "/auth/mcp-token",
          {},
        );
        show(credential.token);
        setId(credential.token_id);
      } else {
        await api(
          "/auth/mcp-token/" + encodeURIComponent(id),
          undefined,
          "DELETE",
        );
        show("");
        setId("");
        done("Credential revoked.");
      }
    } catch (e) {
      report(errorText(e));
    } finally {
      busy(false);
    }
  }
  if (!g.session.can_manage_mcp_tokens)
    return <p>Personal credentials require a registered account.</p>;
  return (
    <div className="stack">
      <Link className="link" to="/profile">
        Back to profile
      </Link>
      <h1>Connect an assistant</h1>
      <section className="card stack">
        <h2>Connection details</h2>
        <p>Streamable HTTP · Bearer authentication</p>
        <code>{location.origin}/mcp</code>
        <p>
          Only give access to an assistant you trust. Save the credential ID
          separately for revocation.
        </p>
        {!raw ? (
          <button
            disabled={pending}
            className="button"
            onClick={() => change(true)}
          >
            <KeyRound />
            Create personal token
          </button>
        ) : (
          <>
            <b>Copy now. Hidden in one minute or when leaving.</b>
            <input
              aria-label="Personal token"
              readOnly
              value={raw}
              onFocus={(e) => e.target.select()}
            />
            <button
              className="button"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(raw);
                  show("");
                  done("Token copied.");
                } catch {
                  report("Select and copy the token manually.");
                }
              }}
            >
              Copy and hide
            </button>
            <button className="link" onClick={() => show("")}>
              Hide now
            </button>
          </>
        )}
      </section>
      <form
        className="card"
        onSubmit={(e) => {
          e.preventDefault();
          void change(false);
        }}
      >
        <label>
          Credential ID
          <input
            required
            value={id}
            autoComplete="off"
            pattern="[a-fA-F0-9\-]{36}"
            onChange={(e) => setId(e.target.value)}
          />
        </label>
        <button disabled={pending || !id} className="pill danger">
          Revoke this credential
        </button>
      </form>
      {result && <p role="status">{result}</p>}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
