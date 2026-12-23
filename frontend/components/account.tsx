"use client";
import { FormEvent, useState } from "react";
import { api, Profile } from "../lib/api";
export function AccountForm({
  token,
  profile,
  onSuccess,
  onLogout,
}: {
  token: string;
  profile: Profile | null;
  onSuccess: (token: string, profile: Profile) => void;
  onLogout: () => void;
}) {
  const [mode, setMode] = useState<"login" | "signup">(
    profile ? "signup" : "login",
  );
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setError("");
    try {
      const details = {
        address: String(form.get("address") || "").trim(),
        city: String(form.get("city") || "").trim(),
        diet: String(form.get("diet") || "veg"),
        budget: Number(form.get("budget")),
        allergens: String(form.get("allergens") || "")
          .split(",")
          .map((s) => s.trim().toLowerCase())
          .filter(Boolean),
      };
      if (profile) {
        const p = await api<Profile>("/profile", token, {
          method: "PATCH",
          body: JSON.stringify(details),
        });
        onSuccess(token, p);
      } else {
        const result = await api<{ token: string; profile: Profile }>(
          `/auth/${mode}`,
          "",
          {
            method: "POST",
            body: JSON.stringify({
              email: String(form.get("email")),
              password: String(form.get("password")),
              ...(mode === "signup" ? details : {}),
            }),
          },
        );
        onSuccess(result.token, result.profile);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <p className="eyebrow">MAKE YOURSELF AT HOME</p>
      <h2 id="account-title">
        {profile
          ? "Your preferences."
          : mode === "login"
            ? "Welcome to the table."
            : "A table just for you."}
      </h2>
      <p className="muted">
        {profile
          ? "Your dietary rules guide every recommendation."
          : "A real account, a saved address, and meals that fit you."}
      </p>
      {!profile && (
        <div className="segmented">
          <button
            className={mode === "login" ? "selected" : ""}
            onClick={() => {
              setMode("login");
              setError("");
            }}
          >
            Sign in
          </button>
          <button
            className={mode === "signup" ? "selected" : ""}
            onClick={() => {
              setMode("signup");
              setError("");
            }}
          >
            Create account
          </button>
        </div>
      )}
      <form onSubmit={submit} className="account-form">
        {error && (
          <p className="alert error" role="alert">
            {error}
          </p>
        )}
        {!profile && (
          <>
            <label>
              Email
              <input
                type="email"
                name="email"
                autoComplete="email"
                required
                placeholder="you@example.com"
              />
            </label>
            <label>
              Password
              <input
                type="password"
                name="password"
                autoComplete={
                  mode === "login" ? "current-password" : "new-password"
                }
                minLength={mode === "signup" ? 10 : 1}
                required
                placeholder={
                  mode === "signup" ? "At least 10 characters" : "Your password"
                }
              />
            </label>
          </>
        )}
        {(profile || mode === "signup") && (
          <>
            <label>
              Delivery address
              <textarea
                name="address"
                defaultValue={profile?.address || ""}
                required
                rows={2}
                maxLength={500}
                placeholder="House, street, neighbourhood"
              />
            </label>
            <div className="form-grid">
              <label>
                City
                <input
                  name="city"
                  defaultValue={profile?.city || ""}
                  minLength={2}
                  required
                  placeholder="e.g. Pune"
                  maxLength={50}
                />
              </label>
              <label>
                Meal budget (₹)
                <input
                  type="number"
                  name="budget"
                  min={1}
                  step={1}
                  defaultValue={profile?.budget || 500}
                  required
                />
              </label>
            </div>
            <label>
              Diet
              <select name="diet" defaultValue={profile?.diet || "veg"}>
                <option value="veg">Vegetarian</option>
                <option value="jain">Jain</option>
                <option value="eggetarian">Eggetarian</option>
                <option value="nonveg">Non-vegetarian</option>
              </select>
            </label>
            <label>
              Allergens to avoid
              <input
                name="allergens"
                defaultValue={profile?.allergens.join(", ") || ""}
                placeholder="e.g. peanuts, dairy"
              />
              <small>
                Comma-separated. Dietary filtering is not a substitute for
                checking with the restaurant about cross-contact.
              </small>
            </label>
          </>
        )}
        <button type="submit" className="primary full" disabled={busy}>
          {busy
            ? "Saving…"
            : profile
              ? "Save preferences"
              : mode === "login"
                ? "Sign in ↗"
                : "Create account ↗"}
        </button>
      </form>
      {profile && (
        <button
          className="text-button full danger"
          onClick={onLogout}
          disabled={busy}
        >
          Sign out
        </button>
      )}
      <p className="fine-print">
        Session is kept in this browser tab. Never share your account token.
      </p>
    </>
  );
}
