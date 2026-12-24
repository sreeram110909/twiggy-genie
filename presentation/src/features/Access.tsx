import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { ArrowLeft, ArrowRight, Eye, EyeOff } from "lucide-react";
import { Brand, Mark, Credits } from "../components/Brand";
import { api, errorText } from "../api/client";
import { Location, addressData } from "./Preferences";

// The API calls an unrestricted menu "nonveg". Budget defaults on the server.
const openMenu = { diet: "nonveg", allergens: [] };


const minimumPasswordLength = 8;

function Password({ confirm = false }) {
  const [show, toggle] = useState(false);
  return (
    <label>
      {confirm ? "Confirm password" : "Password"}
      <span className="password">
        <input
          required
          type={show ? "text" : "password"}
          minLength={minimumPasswordLength}
          maxLength={128}
          name={confirm ? "confirm" : "password"}
          autoComplete={confirm ? "new-password" : "off"}
        />
        <button
          type="button"
          aria-label={show ? "Hide password" : "Show password"}
          onClick={() => toggle(!show)}
        >
          {show ? <EyeOff /> : <Eye />}
        </button>
      </span>
    </label>
  );
}
function Welcome() {
  return (
    <main className="welcome">
      <Mark />
      <h1>
        What are you
        <br />
        craving today?
      </h1>
      <p>Tell Genie your cravings, budget and delivery time.</p>
      <div className="actions">
        <Link className="button orange" to="/try">
          Try Genie <ArrowRight />
        </Link>
        <Link className="pill" to="/login">
          Sign in
        </Link>
      </div>
      <small>Private demo · No account needed</small>
    </main>
  );
}
export function Access({
  page,
  refresh,
}: {
  page: string;
  refresh: () => Promise<void>;
}) {
  const navigate = useNavigate();
  const [credentials, save] = useState<{
    username: string;
    password: string;
  }>();
  const [busy, setBusy] = useState(false),
    [error, setError] = useState("");
  const demo = page === "/try",
    signup = page === "/signup",
    home = page === "/";
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    const data = new FormData(e.currentTarget);
    const login = credentials || {
      username: String(data.get("username")),
      password: String(data.get("password")),
    };
    let created = false;
    try {
      if (demo) {
        const { city, latitude, longitude } = addressData(data);
        await api("/auth/demo", {
          setup: { ...openMenu, city, latitude, longitude },
          eligible_adult_in_india: data.has("adult"),
          synthetic_only: data.has("synthetic"),
          accept_provider_processing: data.has("processing"),
        });
      } else {
        if (signup && !credentials) {
          if (login.password !== data.get("confirm")) {
            setError("Passwords must match.");
            return;
          }
          save(login);
          return;
        }
        if (signup) {
          await api("/auth/signup", {
            ...login,
            ...openMenu,
            address: addressData(data),
          });
          created = true;
          save(undefined);
        }
        await api("/auth/login", login);
      }
      await refresh();
      navigate("/genie", { replace: true });
    } catch (err) {
      setError(
        created
          ? "Account created. Please sign in."
          : err instanceof Error && err.message.startsWith("Enter ")
            ? err.message
            : errorText(err),
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="page access">
      <header>
        <Brand />
        {home ? (
          <div className="flex items-center gap-5">
            <Link className="button" to="/signup">
              Create account
            </Link>
          </div>
        ) : (
          <button
            className="pill"
            onClick={() =>
              credentials ? (save(undefined), setError("")) : navigate("/")
            }
          >
            <ArrowLeft /> Back
          </button>
        )}
      </header>
      {home && new URLSearchParams(location.search).has("ended") && (
        <p role="status" className="notice">
          This session ended. Sign in again or start a new isolated demo. No
          order was retried.
        </p>
      )}
      {home ? (
        <Welcome />
      ) : demo ? (
        <main className="panel consent">
          <form onSubmit={submit}>
            <section className="stack">
              <h1>Try Genie</h1>
              <Location sampleOnly />
            </section>
            <section className="stack privacy">
              <Mark />
              <h2>Your private demo</h2>
              <p>
                Use sample details only. Orders are simulated and no payment is
                taken.
              </p>
              <label className="check">
                <input required type="checkbox" name="adult" />
                I’m 18 or older and eligible to use this demo in India.
              </label>
              <label className="check">
                <input required type="checkbox" name="synthetic" />
                I’ll use sample details only, without personal data.
              </label>
              <label className="check">
                <input required type="checkbox" name="processing" />I agree to
                processing by Groq or Gemini. Messages may be retained or
                reviewed.
              </label>
              {error && <p role="alert">{error}</p>}
              <button disabled={busy} className="button">
                Start demo
              </button>
              <Link className="link" to="/login">
                Sign in instead
              </Link>
            </section>
          </form>
        </main>
      ) : (
        <main className={"auth-grid " + (credentials ? "setup" : "")}>
          <section>
            {signup && (
              <div className="steps">
                <span className={!credentials ? "current" : ""}>1</span>Account{" "}
                <hr />
                <span className={credentials ? "current" : ""}>2</span>
                Delivery
              </div>
            )}
            <h1>
              {signup
                ? credentials
                  ? "Where should we deliver?"
                  : "Let’s get started."
                : "Welcome back."}
            </h1>
            <p>
              {signup
                ? "Set dietary restrictions, allergens and your budget in Profile."
                : "Pick up where you left off with Genie."}
            </p>
            <Mark />
          </section>
          <form className="panel" onSubmit={submit} key={String(!!credentials)}>
            <h2>
              {signup
                ? credentials
                  ? "Delivery address"
                  : "Create account"
                : "Sign in"}
            </h2>
            {credentials ? (
              <Location />
            ) : (
              <>
                <label>
                  Username
                  <input
                    autoComplete="username"
                    name="username"
                    required
                    minLength={3}
                    maxLength={64}
                    pattern="[a-zA-Z0-9_.\-]+"
                  />
                </label>
                <Password />
                {signup && (
                  <>
                    <small>Use at least {minimumPasswordLength} characters.</small>
                    <Password confirm />
                  </>
                )}
              </>
            )}
            {error && <p role="alert">{error}</p>}
            <button className="button" disabled={busy}>
              {credentials
                ? "Save and open Genie"
                : signup
                  ? "Continue"
                  : "Sign in"}
            </button>
            <div className="line">
              {signup ? "Already registered?" : "New here?"}{" "}
              <Link className="link" to={signup ? "/login" : "/signup"}>
                {signup ? "Sign in" : "Create account"}
              </Link>
            </div>
            {!signup && (
              <Link className="link" to="/try">
                Try the demo
              </Link>
            )}
          </form>
        </main>
      )}
      <footer>
        Simulated orders · No payments <Credits />
      </footer>
    </div>
  );
}
