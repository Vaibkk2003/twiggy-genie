"use client";
import { useEffect, useRef, useState } from "react";
import { endpoints } from "@/lib/api";
import type { User } from "@/lib/types";
import { ALLERGENS, DIETS, allergenLabel, dietLabel } from "@/lib/format";
import { Spinner } from "./bits";

export function ProfileMenu({ token, user, onUser, onLogout, onError }: {
  token: string; user: User; onUser: (u: User) => void; onLogout: () => void; onError: (e: unknown) => void;
}) {
  const [open, setOpen] = useState(false);
  const [diet, setDiet] = useState<string>(user.diet);
  const [allergens, setAllergens] = useState<string[]>(user.allergens);
  const [budget, setBudget] = useState(user.default_budget ? String(user.default_budget) : "");
  const [saving, setSaving] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    setDiet(user.diet); setAllergens(user.allergens); setBudget(user.default_budget ? String(user.default_budget) : "");
    const close = (e: MouseEvent) => { if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open, user]);

  async function save() {
    setSaving(true);
    try {
      const b = budget.trim() ? Number(budget) : null;
      onUser(await endpoints.updateMe(token, { diet, allergens, ...(b ? { default_budget: b } : { clear_default_budget: true }) }));
      setOpen(false);
    } catch (e) { onError(e); }
    finally { setSaving(false); }
  }

  const addr = user.addresses.find((a) => a.is_default) ?? user.addresses[0];

  return (
    <div className="profile" ref={ref}>
      <button className="profile-btn" onClick={() => setOpen(!open)} aria-expanded={open} aria-haspopup="dialog">
        <span className="profile-avatar" aria-hidden>{user.name.slice(0, 1).toUpperCase()}</span>
        <span className="profile-sum">
          <span className="profile-name">{user.name}</span>
          <span className="profile-tags">
            {dietLabel(user.diet)}
            {user.allergens.length ? ` · no ${user.allergens.map(allergenLabel).join(", ")}` : ""}
          </span>
        </span>
      </button>
      {open && (
        <div className="popover card" role="dialog" aria-label="Your food profile">
          <div className="small muted">Genie and the order system enforce these on every search, cart change and order.</div>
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
                    onClick={() => setAllergens(on ? allergens.filter((x) => x !== a) : [...allergens, a])}>{allergenLabel(a)}</button>
                );
              })}
            </div>
          </fieldset>
          <label>Usual budget (₹)
            <input inputMode="numeric" value={budget} placeholder="none" onChange={(e) => setBudget(e.target.value.replace(/\D/g, ""))} />
          </label>
          {addr && <div className="small"><span className="muted">Delivering to</span> {addr.label}: {addr.line1}, {addr.city}</div>}
          <div className="row-end">
            <button className="btn btn-ghost btn-sm" onClick={onLogout}>Sign out</button>
            <button className="btn btn-primary btn-sm" onClick={save} disabled={saving}>{saving ? <Spinner /> : "Save"}</button>
          </div>
        </div>
      )}
    </div>
  );
}
