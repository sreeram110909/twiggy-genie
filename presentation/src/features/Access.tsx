import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import {
  ArrowLeft,
  ArrowRight,
  Eye,
  EyeOff,
  Wallet,
  MapPin,
  Leaf,
  NutOff,
  Clock,
} from "lucide-react";
import { Brand, Mark, Tiffin, Credits, Food } from "../components/Brand";
import { api, errorText } from "../api/client";
import {
  Location,
  PreferencesFields,
  addressData,
  prefData,
} from "./Preferences";

function Password({ confirm = false }) {
  const [show, toggle] = useState(false);
  return (
    <label>
      {confirm ? "Confirm password" : "Password"}
      <span className="password">
        <input
          required
          type={show ? "text" : "password"}
          minLength={15}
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
      <section>
        <b className="brand flex items-center gap-3">
          <Mark />
          Your food ordering agent
        </b>
        <h1>
          What are you
          <br /> craving today?
        </h1>
        <p>
          Tell Genie your budget, tastes and timing. You review the order before
          it’s placed.
        </p>
        <Link className="button orange" to="/try">
          Try Genie <ArrowRight />
        </Link>
        <small>No account needed for the demo</small>
      </section>
      <section className="panel sample">
        <p>Example request</p>
        <div className="bubble">Spicy veg under ₹300, in 30 minutes.</div>
        <b className="flex items-center gap-2">
          <Mark />
          Genie
        </b>
        <div className="reply">I’ll check the menu against your limits.</div>
        <div className="example">
          <Food name="Masala Dosa" />
          <div>
            <strong>What I’ll check</strong>
            <span>
              <Leaf /> Vegetarian
            </span>
            <span>
              <Clock /> Within 30 min
            </span>
          </div>
        </div>
        <div className="line">
          Spicy <span>·</span> Under ₹300 <span>·</span> Approval required
        </div>
      </section>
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
      if (demo)
        await api("/auth/demo", {
          eligible_adult_in_india: data.has("adult"),
          synthetic_only: data.has("synthetic"),
          accept_provider_processing: data.has("processing"),
        });
      else {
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
            ...prefData(data),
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
            <Link to="/login">Sign in</Link>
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
            <h1>Try Genie</h1>
            <h2>Your own private demo.</h2>
            <p>
              Orders are simulated. No payment is taken. This temporary account
              is separate from registered accounts.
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
          </form>
          <aside>
            <h2>Your sample profile</h2>
            <p>
              <MapPin />
              Bengaluru
            </p>
            <p>
              <Leaf />
              Vegetarian
            </p>
            <p>
              <NutOff />
              Exclude peanuts
            </p>
            <p>
              <Wallet />
              ₹500 default budget
            </p>
            <Tiffin />
          </aside>
        </main>
      ) : (
        <main className={"auth-grid " + (credentials ? "setup" : "")}>
          <section>
            {signup && (
              <div className="steps">
                <span className={!credentials ? "current" : ""}>1</span>Account{" "}
                <hr />
                <span className={credentials ? "current" : ""}>2</span>
                Preferences
              </div>
            )}
            <h1>
              {signup
                ? credentials
                  ? "How do you eat?"
                  : "Let’s get started."
                : "Welcome back."}
            </h1>
            <p>
              {signup
                ? "Genie checks your choices before adding a dish."
                : "Pick up where you left off with Genie."}
            </p>
            <Tiffin />
          </section>
          <form className="panel" onSubmit={submit} key={String(!!credentials)}>
            <h2>
              {signup
                ? credentials
                  ? "Your preferences"
                  : "Create account"
                : "Sign in"}
            </h2>
            {credentials ? (
              <>
                <Location />
                <PreferencesFields />
              </>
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
                    <small>Use at least 15 characters.</small>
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
