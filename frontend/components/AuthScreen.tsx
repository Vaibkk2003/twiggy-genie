"use client";
import { useEffect, useState, type FormEvent } from "react";
import { ApiError, endpoints } from "@/lib/api";
import { ALLERGENS, CITIES, DIETS, allergenLabel } from "@/lib/format";
import type { TokenOut } from "@/lib/types";
import { Spinner } from "./bits";

type Tab = "try" | "login" | "signup";

export function AuthScreen({ onAuthed }: { onAuthed: (t: TokenOut) => void }) {
  const [tab, setTab] = useState<Tab>("try");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [server, setServer] = useState<"checking" | "slow" | "up" | "down">("checking");

  // Free hosting tiers sleep when idle; tell the user while the first request wakes the server.
  useEffect(() => {
    let done = false;
    const slow = setTimeout(() => !done && setServer("slow"), 2500);
    endpoints.health().then(() => setServer("up")).catch(() => setServer("down")).finally(() => {
      done = true;
      clearTimeout(slow);
    });
    return () => clearTimeout(slow);
  }, []);

  // shared profile fields
  const [diet, setDiet] = useState("veg");
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState("Bengaluru");
  const [budget, setBudget] = useState("");
  // credentials
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [line1, setLine1] = useState("");

  async function run(fn: () => Promise<TokenOut>) {
    setBusy(true);
    setError(null);
    try {
      onAuthed(await fn());
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Something went wrong. Please try again.");
    } finally {
      setBusy(false);
    }
  }

  const budgetNum = budget.trim() ? Number(budget) : null;

  function submit(e: FormEvent) {
    e.preventDefault();
    if (tab === "try") run(() => endpoints.evalToken({ diet, allergens, city, budget: budgetNum }));
    else if (tab === "login") run(() => endpoints.login(email, password));
    else
      run(() => endpoints.signup({
        name, email, password, diet, allergens, default_budget: budgetNum,
        address: { label: "Home", line1: line1 || `${city} centre`, city, is_default: true },
      }));
  }

  return (
    <main className="auth">
      <section className="auth-hero">
        <div className="brand brand-lg"><span className="brand-mark">✦</span> Twiggy Genie</div>
        <h1>Tell Genie what you feel like eating.</h1>
        <p className="lede">
          It searches 120 restaurants, builds your cart, and only orders after you confirm. Your diet and allergies are
          checked by the server at every step, not just remembered by the AI.
        </p>
        <ul className="hero-points">
          <li><b>Spicy, under ₹300, in 30 min?</b> Genie applies every constraint at once.</li>
          <li><b>“Make it two.”</b> Edit the order in plain words.</li>
          <li><b>Nothing is placed without your yes.</b> Orders over ₹2,000 need a second yes.</li>
        </ul>
      </section>

      <section className="auth-card card" aria-label="Sign in">
        <div className="tabs" role="tablist">
          {([["try", "Try instantly"], ["login", "Log in"], ["signup", "Sign up"]] as const).map(([k, label]) => (
            <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "tab active" : "tab"}
              onClick={() => { setTab(k); setError(null); }} type="button">{label}</button>
          ))}
        </div>

        <form onSubmit={submit} className="form">
          {tab === "try" && <p className="muted small">Creates a private test account with the preferences below. No email needed.</p>}

          {tab !== "try" && (
            <>
              {tab === "signup" && (
                <label>Name<input value={name} onChange={(e) => setName(e.target.value)} required maxLength={100} autoComplete="name" /></label>
              )}
              <label>Email<input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" /></label>
              <label>Password
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required
                  minLength={tab === "signup" ? 8 : 1} maxLength={72} autoComplete={tab === "signup" ? "new-password" : "current-password"} />
              </label>
            </>
          )}

          {tab !== "login" && (
            <>
              <fieldset>
                <legend>Diet</legend>
                <div className="seg">
                  {DIETS.map((d) => (
                    <button type="button" key={d.value} className={diet === d.value ? "seg-btn on" : "seg-btn"}
                      aria-pressed={diet === d.value} onClick={() => setDiet(d.value)}>{d.label}</button>
                  ))}
                </div>
              </fieldset>
              <fieldset>
                <legend>Allergies</legend>
                <div className="toggles">
                  {ALLERGENS.map((a) => {
                    const on = allergens.includes(a);
                    return (
                      <button type="button" key={a} className={on ? "toggle on" : "toggle"} aria-pressed={on}
                        onClick={() => setAllergens(on ? allergens.filter((x) => x !== a) : [...allergens, a])}>
                        {allergenLabel(a)}
                      </button>
                    );
                  })}
                </div>
              </fieldset>
              <div className="row2">
                <label>City
                  <select value={city} onChange={(e) => setCity(e.target.value)}>
                    {CITIES.map((c) => <option key={c}>{c}</option>)}
                  </select>
                </label>
                <label>Usual budget (₹, optional)
                  <input inputMode="numeric" pattern="[0-9]*" value={budget} placeholder="e.g. 500"
                    onChange={(e) => setBudget(e.target.value.replace(/\D/g, ""))} />
                </label>
              </div>
              {tab === "signup" && (
                <label>Delivery address<input value={line1} onChange={(e) => setLine1(e.target.value)} placeholder="Flat, street, area" maxLength={300} /></label>
              )}
            </>
          )}

          {error && <div className="alert alert-error" role="alert">{error}</div>}
          {server === "slow" && <div className="alert alert-info"><Spinner /> Waking up the server, this can take up to a minute on the free tier…</div>}
          {server === "down" && <div className="alert alert-error">The server isn&apos;t responding right now. You can still try; it may be starting up.</div>}

          <button className="btn btn-primary btn-lg" disabled={busy} type="submit">
            {busy ? <Spinner /> : null}
            {tab === "try" ? "Start ordering" : tab === "login" ? "Log in" : "Create account"}
          </button>
        </form>
      </section>
    </main>
  );
}
