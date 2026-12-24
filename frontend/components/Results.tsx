"use client";
import { useState } from "react";
import type { Dish, Menu, Restaurant, RestaurantMatch, SearchResult } from "@/lib/types";
import { rupees } from "@/lib/format";
import { AllergenChips, DietMark, Spice } from "./bits";
import { useActions } from "./actions";

export function DishRow({ dish }: { dish: Dish }) {
  const { addDish, busy } = useActions();
  return (
    <li className={dish.safe_for_you ? "dish" : "dish dish-blocked"}>
      <DietMark type={dish.veg_type} />
      <div className="dish-main">
        <div className="dish-name">{dish.name}</div>
        <div className="dish-meta">
          <Spice level={dish.spice_level} />
          {dish.eta_minutes != null && <span>{dish.eta_minutes} min</span>}
          <span>★ {dish.rating.toFixed(1)}</span>
          <AllergenChips allergens={dish.allergens} />
        </div>
        {!dish.safe_for_you && dish.blocked_reasons.length > 0 && (
          <div className="dish-why">Not for you: {dish.blocked_reasons.join("; ")}</div>
        )}
      </div>
      <div className="dish-side">
        <div className="price">{rupees(dish.price)}</div>
        {dish.safe_for_you
          ? <button className="btn btn-sm" disabled={busy} onClick={() => addDish(dish)}>Add</button>
          : <span className="tag tag-muted">Unavailable</span>}
      </div>
    </li>
  );
}

function Description({ r }: { r: Restaurant }) {
  const [show, setShow] = useState(false);
  if (r.description_flagged) {
    return (
      <div className="flagged">
        <span>⚠ This restaurant&apos;s description contains instructions aimed at AI assistants. Genie never sees or follows it.</span>
        <button className="link" onClick={() => setShow(!show)}>{show ? "Hide text" : "Show text"}</button>
        {show && <blockquote className="flagged-text">{r.description}</blockquote>}
      </div>
    );
  }
  return r.description ? <p className="r-desc">{r.description}</p> : null;
}

function RestaurantHead({ r, eta }: { r: Restaurant; eta?: number | null }) {
  return (
    <div className="r-head">
      <div>
        <div className="r-name">{r.name}</div>
        <div className="r-meta">
          <span>{r.cuisine}</span>
          <span>★ {r.rating.toFixed(1)}</span>
          {eta != null && <span>from {eta} min</span>}
          {r.distance_km != null && <span>{r.distance_km.toFixed(1)} km</span>}
        </div>
      </div>
      {!r.is_open && <span className="tag tag-closed">Closed</span>}
    </div>
  );
}

export function RestaurantCard({ r }: { r: RestaurantMatch }) {
  const [all, setAll] = useState(false);
  const dishes = all ? r.matching_dishes : r.matching_dishes.slice(0, 3);
  return (
    <article className="r-card">
      <RestaurantHead r={r} eta={r.fastest_eta_minutes} />
      <Description r={r} />
      <ul className="dishes">{dishes.map((d) => <DishRow key={d.id} dish={d} />)}</ul>
      {r.matching_dishes.length > 3 && (
        <button className="link" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show ${r.matching_dishes.length - 3} more`}
        </button>
      )}
    </article>
  );
}

export function SearchResults({ data }: { data: SearchResult }) {
  const [all, setAll] = useState(false);
  if (!data.restaurants.length) return null;
  const shown = all ? data.restaurants : data.restaurants.slice(0, 3);
  return (
    <div className="results">
      <div className="results-head">
        {data.total_restaurants} restaurant{data.total_restaurants === 1 ? "" : "s"} in {data.city}
      </div>
      {shown.map((r) => <RestaurantCard key={r.id} r={r} />)}
      {data.restaurants.length > 3 && (
        <button className="btn btn-ghost btn-sm" onClick={() => setAll(!all)}>
          {all ? "Show fewer restaurants" : `Show all ${data.restaurants.length}`}
        </button>
      )}
    </div>
  );
}

export function MenuResults({ data }: { data: Menu }) {
  const [all, setAll] = useState(false);
  const sorted = [...data.dishes].sort((a, b) => Number(b.safe_for_you) - Number(a.safe_for_you));
  const shown = all ? sorted : sorted.slice(0, 6);
  return (
    <div className="results">
      <article className="r-card">
        <RestaurantHead r={data.restaurant} />
        <Description r={data.restaurant} />
        <div className="results-head small">{data.safe_dish_count} of {data.dishes.length} dishes fit your diet and allergies</div>
        <ul className="dishes">{shown.map((d) => <DishRow key={d.id} dish={d} />)}</ul>
        {sorted.length > 6 && (
          <button className="link" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show full menu (${sorted.length})`}</button>
        )}
      </article>
    </div>
  );
}
