"use client";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { GroupPeople } from "@/components/GroupBox";
import { AllergenChips, DietMark, Spice, Spinner } from "@/components/bits";
import { ApiError, endpoints } from "@/lib/api";
import { ALLERGENS, DIETS, allergenLabel, rupees, timeOf } from "@/lib/format";
import type { GroupDish, GroupOrder } from "@/lib/types";

const CLOSED: Record<string, string> = {
  closed: "This group order is closed. The host is placing it now.",
  cancelled: "The host cancelled this group order.",
  expired: "This link has expired. Ask the host for a new one.",
};

/** What a friend sees after opening a shared link: say who you are, then pick dishes. No account. */
export default function GroupPage() {
  const [link, setLink] = useState<string | null>(null);
  const [g, setG] = useState<GroupOrder | null>(null);
  const [me, setMe] = useState<{ member_id: number; member_token: string } | null>(null);
  const [menu, setMenu] = useState<GroupDish[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [name, setName] = useState("");
  const [diet, setDiet] = useState("veg");
  const [allergens, setAllergens] = useState<string[]>([]);

  const fail = useCallback((e: unknown) => setError(e instanceof ApiError ? e.message : "Something went wrong."), []);

  useEffect(() => {
    const read = () => {
      const t = window.location.hash.slice(1);
      setLink(t);
      setG(null); setMenu(null); setError(null);
      try { setMe(JSON.parse(localStorage.getItem(`tg.group.${t}`) ?? "null")); } catch { setMe(null); }
    };
    read();
    window.addEventListener("hashchange", read);
    return () => window.removeEventListener("hashchange", read);
  }, []);

  const status = g?.status;
  useEffect(() => {
    if (!link) return;
    const load = () => endpoints.group(link).then(setG).catch((e) => { if (e instanceof ApiError && e.status === 404) fail(e); });
    load();
    if (status && status !== "open") return;
    const t = setInterval(load, 6000);
    return () => clearInterval(t);
  }, [link, status, fail]);

  useEffect(() => {
    if (link && me) endpoints.groupMenu(link, me.member_token).then(setMenu).catch(fail);
  }, [link, me, fail]);

  async function join(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      const m = await endpoints.joinGroup(link!, { name, diet, allergens });
      localStorage.setItem(`tg.group.${link}`, JSON.stringify(m));
      setMe(m);
    } catch (err) { fail(err); } finally { setBusy(false); }
  }

  async function setQty(dish: string, quantity: number) {
    setBusy(true); setError(null);
    try { setG(await endpoints.setGroupItem(link!, me!.member_token, dish, quantity)); }
    catch (err) { fail(err); } finally { setBusy(false); }
  }

  const mine = g?.members.find((m) => m.id === me?.member_id);
  const qty = (id: string) => mine?.items.find((i) => i.dish_id === id)?.quantity ?? 0;
  const blocked = menu?.filter((d) => !d.allowed).length ?? 0;

  return (
    <main className="group-page">
      <div className="brand"><span className="brand-mark">✦</span> Twiggy Genie</div>
      {link === "" && <div className="alert alert-error">This link is incomplete. Ask your friend to send it again.</div>}
      {error && <div className="alert alert-error" role="alert">{error}</div>}
      {link && !g && !error && <div className="panel-empty"><Spinner /><p>Opening the group order…</p></div>}

      {g && (
        <>
          <header>
            <h1>{g.host_name} is ordering from {g.restaurant_name}</h1>
            {status === "open"
              ? <p className="muted">Add what you want. {g.host_name} places the order. Open until {timeOf(g.expires_at)}.</p>
              : <div className="alert alert-info">{CLOSED[g.status]}</div>}
          </header>

          {status === "open" && !me && (
            <form className="card form group-form" onSubmit={join}>
              <label>Your name<input value={name} onChange={(e) => setName(e.target.value)} required maxLength={40} autoComplete="given-name" /></label>
              <fieldset>
                <legend>Your diet</legend>
                <div className="seg">
                  {DIETS.map((d) => (
                    <button type="button" key={d.value} className={diet === d.value ? "seg-btn on" : "seg-btn"}
                      aria-pressed={diet === d.value} onClick={() => setDiet(d.value)}>{d.label}</button>
                  ))}
                </div>
              </fieldset>
              <fieldset>
                <legend>Your allergies (used to hide unsafe dishes, not shown to the group)</legend>
                <div className="toggles">
                  {ALLERGENS.map((a) => {
                    const on = allergens.includes(a);
                    return (
                      <button type="button" key={a} className={on ? "toggle on" : "toggle"} aria-pressed={on}
                        onClick={() => setAllergens(on ? allergens.filter((x) => x !== a) : [...allergens, a])}>{allergenLabel(a)}</button>
                    );
                  })}
                </div>
              </fieldset>
              <button className="btn btn-primary btn-lg" disabled={busy || !name.trim()}>See the menu</button>
            </form>
          )}

          <section className="card group-card"><h2>So far</h2><GroupPeople g={g} meId={me?.member_id} /></section>

          {status === "open" && me && (menu ? (
            <section className="card group-card">
              <h2>Menu</h2>
              {blocked > 0 && <p className="muted small">{blocked} dishes are hidden because they don&apos;t suit you or this group order.</p>}
              <ul className="dishes">
                {menu.filter((d) => d.allowed).map((d) => (
                  <li key={d.id} className="dish">
                    <DietMark type={d.veg_type} />
                    <div className="dish-main">
                      <div className="dish-name">{d.name}</div>
                      <div className="dish-meta"><Spice level={d.spice_level} /><span>★ {d.rating.toFixed(1)}</span><AllergenChips allergens={d.allergens} /></div>
                    </div>
                    <div className="dish-side">
                      <div className="price">{rupees(d.price)}</div>
                      {qty(d.id) ? (
                        <div className="stepper" aria-label={`Quantity of ${d.name}`}>
                          <button onClick={() => setQty(d.id, qty(d.id) - 1)} disabled={busy} aria-label={`Fewer ${d.name}`}>−</button>
                          <span>{qty(d.id)}</span>
                          <button onClick={() => setQty(d.id, qty(d.id) + 1)} disabled={busy || qty(d.id) >= 10} aria-label={`More ${d.name}`}>+</button>
                        </div>
                      ) : <button className="btn btn-sm" disabled={busy} onClick={() => setQty(d.id, 1)} aria-label={`Add ${d.name}`}>Add</button>}
                    </div>
                  </li>
                ))}
              </ul>
              {blocked === menu.length && <p>No dish here can be confirmed safe for you.</p>}
            </section>
          ) : !error && <div className="panel-empty"><Spinner /></div>)}
        </>
      )}
    </main>
  );
}
