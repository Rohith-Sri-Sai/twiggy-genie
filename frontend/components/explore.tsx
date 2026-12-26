"use client";
import { FormEvent, useEffect, useState } from "react";
import {
  api,
  Menu,
  Profile,
  Restaurant,
  money,
  isDishEligible,
} from "../lib/api";
import { Icon } from "./icon";
export function Explore({
  token,
  profile,
  onAdd,
  busy,
}: {
  token: string;
  profile: Profile | null;
  onAdd: (id: string) => Promise<void>;
  busy: boolean;
}) {
  const [restaurants, setRestaurants] = useState<Restaurant[]>([]);
  const [menu, setMenu] = useState<Menu | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  async function search(form?: HTMLFormElement) {
    if (!token) return;
    setLoading(true);
    setError("");
    setMenu(null);
    try {
      const params = new URLSearchParams();
      if (form) {
        const values = new FormData(form);
        for (const key of [
          "city",
          "cuisine",
          "max_price",
          "min_rating",
          "max_eta_minutes",
        ]) {
          const value = String(values.get(key) || "").trim();
          if (value) params.set(key, value);
        }
        params.set("open_only", values.get("open_only") ? "true" : "false");
        if (values.get("pure_veg")) params.set("pure_veg", "true");
      } else if (profile?.city) params.set("city", profile.city);
      setRestaurants(await api<Restaurant[]>(`/restaurants?${params}`, token));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }
  useEffect(() => {
    if (token) void search();
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  async function openMenu(id: string) {
    setLoading(true);
    setError("");
    try {
      setMenu(await api<Menu>(`/restaurants/${id}/menu`, token));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setLoading(false);
    }
  }
  return (
    <div className="explore-panel">
      <p className="muted explore-intro">
        Browse the real catalogue, with your dietary preferences in mind.
      </p>
      <form
        className="filters"
        onSubmit={(e: FormEvent<HTMLFormElement>) => {
          e.preventDefault();
          void search(e.currentTarget);
        }}
      >
        <div className="filter-fields">
          <label>
            City
            <input
              name="city"
              placeholder="Any city"
              defaultValue={profile?.city || ""}
            />
          </label>
          <label>
            Cuisine
            <input name="cuisine" placeholder="Any cuisine" />
          </label>
          <label>
            Dish price up to (₹)
            <input
              name="max_price"
              type="number"
              min={1}
              placeholder="Any price"
            />
          </label>
          <label>
            Minimum rating
            <input
              name="min_rating"
              type="number"
              min={0}
              max={5}
              step="0.1"
              placeholder="Any rating"
            />
          </label>
          <label>
            ETA up to (min)
            <input
              name="max_eta_minutes"
              type="number"
              min={1}
              placeholder="Any ETA"
            />
          </label>
        </div>
        <div className="filter-bottom">
          <label className="check">
            <input type="checkbox" name="open_only" defaultChecked /> Open now
          </label>
          <label className="check">
            <input type="checkbox" name="pure_veg" /> Pure-veg restaurants only
          </label>
          <button
            className="primary"
            disabled={!token || loading}
            type="submit"
          >
            {loading ? "Finding…" : "Find food"}
          </button>
        </div>
      </form>
      <p className="fine-print">
        Vegetarian dishes can come from mixed-menu restaurants. Select pure-veg
        only if you want that restriction. ETAs use approximate city-centre
        distance.
      </p>
      {error && (
        <p className="alert error" role="alert">
          {error}
        </p>
      )}
      {loading && (
        <p role="status" className="loading-label">
          Checking the catalogue…
        </p>
      )}
      {menu ? (
        <section className="menu-panel">
          <button className="text-button" onClick={() => setMenu(null)}>
            ← All restaurants
          </button>
          <div className="row menu-heading">
            <h2>{menu.restaurant.name}</h2>
            <span className={`pill ${menu.restaurant.is_open ? "open" : ""}`}>
              {menu.restaurant.is_open ? "Open now" : "Closed"}
            </span>
          </div>
          <div className="dish-list">
            {menu.dishes.map((d) => {
              const eligible = isDishEligible(d);
              return (
                <article key={d.id} className="dish">
                  <div>
                    <div className="dish-meta">
                      <span
                        className={`diet-dot ${d.veg_type === "nonveg" ? "nonveg" : ""}`}
                      />
                      {d.veg_type} {d.jain_friendly ? "· Jain-friendly" : ""}
                      {d.spice_level != null
                        ? ` · Spice ${d.spice_level}/5`
                        : ""}
                    </div>
                    <h3>{d.name}</h3>
                    <p>
                      {d.prep_minutes} min prep · ★ {d.rating}
                    </p>
                    <small>
                      {d.allergens.length
                        ? `Contains: ${d.allergens.join(", ")}`
                        : "No listed allergens — check cross-contact with restaurant."}
                    </small>
                    {!eligible && (
                      <small className="danger">
                        {d.ineligibility_reasons?.join(", ") ||
                          "Not eligible for your current preferences."}
                      </small>
                    )}
                  </div>
                  <div className="dish-action">
                    <b>{money(d.price)}</b>
                    <button
                      className="add-button"
                      disabled={busy || !eligible || !menu.restaurant.is_open}
                      onClick={() => void onAdd(d.id)}
                    >
                      Add +
                    </button>
                  </div>
                </article>
              );
            })}
            {!menu.dishes.length && (
              <p className="empty-state">
                No dishes found for this restaurant.
              </p>
            )}
          </div>
        </section>
      ) : (
        <>
          <div className="results-heading">
            <span className="eyebrow">
              {restaurants.length} RESTAURANTS FOUND
            </span>
            <span className="fine-print">
              Eligible dishes only count your current preferences
            </span>
          </div>
          <div className="restaurant-grid">
            {restaurants.map((r, i) => (
              <button
                key={r.id}
                className="restaurant"
                disabled={loading}
                onClick={() => void openMenu(r.id)}
              >
                <div className="restaurant-top">
                  <span className="restaurant-index">
                    {String(i + 1).padStart(2, "0")}
                  </span>
                  <span className={`pill ${r.is_open ? "open" : ""}`}>
                    {r.is_open ? "Open now" : "Closed"}
                  </span>
                </div>
                <h2>{r.name}</h2>
                <p>
                  {r.cuisine} · {r.city}
                </p>
                <div className="restaurant-rating">
                  <b>★ {r.rating}</b>
                  <span>
                    {r.estimated_eta_minutes != null
                      ? `~${r.estimated_eta_minutes} min`
                      : "ETA unavailable"}
                  </span>
                </div>
                <div className="restaurant-bottom">
                  <span>
                    {r.eligible_dish_count} eligible dishes
                    {r.minimum_eligible_price != null
                      ? ` · from ${money(r.minimum_eligible_price)}`
                      : ""}
                  </span>
                  <Icon name="chevron" />
                </div>
              </button>
            ))}
          </div>
          {!loading && !restaurants.length && (
            <div className="empty-state">
              <h3>
                {token
                  ? "No matches on this table."
                  : "Your neighbourhood awaits."}
              </h3>
              <p>
                {token
                  ? "Try another city or relax your filters."
                  : "Sign in to discover restaurants for your preferences."}
              </p>
            </div>
          )}
        </>
      )}
    </div>
  );
}
