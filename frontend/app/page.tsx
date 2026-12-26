"use client";
import { FormEvent, useEffect, useRef, useState } from "react";
import {
  api,
  Cart,
  Menu,
  Order,
  Preview,
  Profile,
  Restaurant,
  money,
} from "../lib/api";
import { ChatProvider, consumeSSE } from "../lib/stream";
import { AccountForm } from "../components/account";
import { Explore } from "../components/explore";
import { Icon } from "../components/icon";

type Message = { id: string; role: "user" | "assistant"; text: string };
type ProviderOption = { id: ChatProvider; name: string; available: boolean };
type ProviderResult = {
  conversation_id: string;
  provider: ChatProvider;
  switched: boolean;
  message?: string;
};
type Trace = {
  id: string;
  name: string;
  input?: unknown;
  output?: unknown;
  running: boolean;
};
const starterPrompts = [
  "Find a dinner that fits my budget",
  "What can I eat with my dietary preferences?",
  "Help me put together an order",
];
export default function Home() {
  const [token, setToken] = useState("");
  const [profile, setProfile] = useState<Profile | null>(null);
  const [hydrated, setHydrated] = useState(false);
  const [view, setView] = useState<"operate" | "explore" | "orders">("operate");
  const [account, setAccount] = useState(false);
  const [cart, setCart] = useState<Cart | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [traces, setTraces] = useState<Trace[]>([]);
  const [draft, setDraft] = useState("");
  const [conversation, setConversation] = useState<string>();
  const [provider, setProvider] = useState<ChatProvider>("gemini");
  const [providers, setProviders] = useState<ProviderOption[]>([]);
  const [providerStatus, setProviderStatus] = useState<
    "loading" | "ready" | "unavailable"
  >("loading");
  const [switchingProvider, setSwitchingProvider] = useState(false);
  const sessionVersion = useRef(0);
  const [streaming, setStreaming] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [address, setAddress] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [order, setOrder] = useState<Order | null>(null);
  const [history, setHistory] = useState<Order[]>([]);
  const [historyError, setHistoryError] = useState("");
  useEffect(() => {
    const saved = sessionStorage.getItem("twiggy.session");
    if (saved) {
      try {
        const data = JSON.parse(saved);
        setToken(data.token);
        setProfile(data.profile);
        setAddress(data.profile.address || "");
      } catch {
        sessionStorage.removeItem("twiggy.session");
      }
    }
    setHydrated(true);
  }, []);
  async function refreshCart(auth = token) {
    if (!auth) return;
    const version = sessionVersion.current;
    const next = await api<Cart>("/cart", auth);
    if (version === sessionVersion.current) setCart(next);
    return next;
  }
  useEffect(() => {
    if (!token) return;
    let active = true;
    const controller = new AbortController();
    setProviderStatus("loading");
    api<{ default_provider: ChatProvider; providers: ProviderOption[] }>(
      "/chat/providers",
      token,
      { signal: controller.signal },
    )
      .then((result) => {
        if (!active) return;
        const options = result.providers.filter(
          (p) => p.id === "gemini" || p.id === "groq",
        );
        setProviders(options);
        setProvider(
          options.find((p) => p.id === result.default_provider && p.available)
            ?.id ||
            options.find((p) => p.available)?.id ||
            result.default_provider,
        );
        setProviderStatus("ready");
      })
      .catch(() => {
        if (active) setProviderStatus("unavailable");
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [token]);
  useEffect(() => {
    if (!token) return;
    let active = true;
    api<Profile>("/profile", token)
      .then((p) => {
        if (active) {
          setProfile(p);
          setAddress(p.address || "");
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    refreshCart().catch((e) => {
      if (active) setError(e.message);
    });
    return () => {
      active = false;
    };
  }, [token]); // eslint-disable-line react-hooks/exhaustive-deps
  async function loadOrders() {
    setHistoryError("");
    try {
      const result = await api<Order[] | { orders: Order[] }>("/orders", token);
      setHistory(Array.isArray(result) ? result : result.orders);
    } catch (e) {
      setHistoryError((e as Error).message);
    }
  }
  useEffect(() => {
    if (view === "orders" && token) void loadOrders();
  }, [view, token]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!order || ["delivered", "cancelled"].includes(order.status)) return;
    const timer = setInterval(() => {
      api<Order>(`/orders/${order.order_id}`, token)
        .then(setOrder)
        .catch((e) => setError(e.message));
    }, 5000);
    return () => clearInterval(timer);
  }, [order?.order_id, order?.status, token]); // eslint-disable-line react-hooks/exhaustive-deps
  function signedIn(auth: string, p: Profile) {
    setToken(auth);
    setProfile(p);
    setAddress(p.address || "");
    setAccount(false);
    setError("");
    sessionStorage.setItem(
      "twiggy.session",
      JSON.stringify({ token: auth, profile: p }),
    );
    setPreview(null);
    void refreshCart(auth).catch((e) => setError(e.message));
  }
  function signOut() {
    sessionVersion.current += 1;
    abort.current?.abort();
    sessionStorage.removeItem("twiggy.session");
    setToken("");
    setProfile(null);
    setCart(null);
    setMessages([]);
    setTraces([]);
    setConversation(undefined);
    setProvider("gemini");
    setProviders([]);
    setProviderStatus("loading");
    setSwitchingProvider(false);
    setStreaming(false);
    setBusy(false);
    setDraft("");
    setNotice("");
    setPreview(null);
    setOrder(null);
    setHistory([]);
    setError("");
    setAccount(false);
  }
  async function action(fn: () => Promise<void>) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await fn();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }
  async function editCart(dishId: string, quantity: number) {
    await action(async () => {
      if (quantity === 0)
        await api(`/cart/items/${dishId}`, token, { method: "DELETE" });
      else
        await api(`/cart/items/${dishId}`, token, {
          method: "PUT",
          body: JSON.stringify({ quantity }),
        });
      setPreview(null);
      await refreshCart();
    });
  }
  async function add(dishId: string) {
    await action(async () => {
      await api("/cart/items", token, {
        method: "POST",
        body: JSON.stringify({ dish_id: dishId, quantity: 1 }),
      });
      setPreview(null);
      await refreshCart();
      setNotice("Added to your cart.");
    });
  }
  async function send(text = draft) {
    if (
      !text.trim() ||
      streaming ||
      busy ||
      switchingProvider ||
      !token ||
      providerStatus === "loading" ||
      (providerStatus === "ready" &&
        !providers.some((p) => p.id === provider && p.available))
    )
      return;
    const version = sessionVersion.current;
    setError("");
    setDraft("");
    setStreaming(true);
    setPreview(null);
    const assistantId = crypto.randomUUID();
    setMessages((m) => [
      ...m,
      { id: crypto.randomUUID(), role: "user", text: text.trim() },
      { id: assistantId, role: "assistant", text: "" },
    ]);
    const controller = new AbortController();
    abort.current = controller;
    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({
          message: text.trim(),
          conversation_id: conversation,
          provider,
        }),
        signal: controller.signal,
      });
      if (!res.ok) {
        let message = `Chat is unavailable (${res.status}).`;
        try {
          const data = await res.json();
          if (typeof data.detail === "string") message = data.detail;
        } catch {}
        throw new Error(message);
      }
      if (!res.body) throw new Error("The backend returned no stream.");
      await consumeSSE(res.body, (event) => {
        if (version !== sessionVersion.current) return;
        if (
          (event.type === "provider" || event.type === "done") &&
          event.provider
        )
          setProvider(event.provider);
        if (event.type === "provider") {
          if (event.switched) setPreview(null);
          if (event.message) setNotice(event.message);
        }
        if (event.type === "token")
          setMessages((m) =>
            m.map((x) =>
              x.id === assistantId
                ? { ...x, text: x.text + (event.text || "") }
                : x,
            ),
          );
        if (event.type === "tool_start")
          setTraces((t) => [
            ...t,
            {
              id: crypto.randomUUID(),
              name: event.name || "tool",
              input: event.input,
              running: true,
            },
          ]);
        if (event.type === "tool_end")
          setTraces((t) => {
            const next = [...t];
            const index = next.findLastIndex(
              (x) => x.running && x.name === event.name,
            );
            if (index >= 0)
              next[index] = {
                ...next[index],
                running: false,
                output: event.output,
              };
            else
              next.push({
                id: crypto.randomUUID(),
                name: event.name || "tool",
                output: event.output,
                running: false,
              });
            return next;
          });
        if (event.type === "cart") {
          setCart(event.cart as Cart);
          setPreview(null);
        }
        if (event.type === "order") setOrder(event.order as Order);
        if (event.type === "error") {
          const message = event.message || "The assistant reported an error.";
          const failure =
            event.code === "provider_rate_limit"
              ? `${message} You can manually choose another configured provider below, or wait and try later. Nothing will be resent automatically; check your cart before sending a new message.`
              : message;
          setError(failure);
          setMessages((m) =>
            m.map((x) =>
              x.id === assistantId
                ? { ...x, text: x.text ? `${x.text}\n\n${failure}` : failure }
                : x,
            ),
          );
        }
        if (
          (event.type === "provider" || event.type === "done") &&
          event.conversation_id
        )
          setConversation(event.conversation_id);
      });
      if (version !== sessionVersion.current) return;
      await refreshCart();
    } catch (e) {
      if (version !== sessionVersion.current) return;
      const failure =
        (e as Error).name === "AbortError"
          ? "Response stopped. Any completed server actions remain in effect. Review your cart before continuing."
          : (e as Error).message;
      if ((e as Error).name !== "AbortError") setError(failure);
      else setNotice(failure);
      setMessages((m) =>
        m.map((x) =>
          x.id === assistantId
            ? { ...x, text: x.text ? `${x.text}\n\n${failure}` : failure }
            : x,
        ),
      );
    } finally {
      if (version === sessionVersion.current) {
        setStreaming(false);
        abort.current = null;
      }
    }
  }
  async function switchProvider(next: ChatProvider) {
    if (
      !token ||
      streaming ||
      busy ||
      switchingProvider ||
      next === provider ||
      !providers.some((p) => p.id === next && p.available)
    )
      return;
    if (!conversation) {
      setProvider(next);
      return;
    }
    const version = sessionVersion.current;
    const controller = new AbortController();
    abort.current = controller;
    setSwitchingProvider(true);
    setError("");
    setNotice("");
    try {
      const result = await api<ProviderResult>("/chat/provider", token, {
        method: "POST",
        body: JSON.stringify({ conversation_id: conversation, provider: next }),
        signal: controller.signal,
      });
      if (version !== sessionVersion.current) return;
      setProvider(result.provider);
      setConversation(result.conversation_id);
      setPreview(null);
      setNotice(
        result.message ||
          "Provider updated. Your cart is kept; request a fresh checkout preview before confirming an order. No message was resent.",
      );
      await refreshCart();
    } catch (e) {
      if (version === sessionVersion.current) setError((e as Error).message);
    } finally {
      if (version === sessionVersion.current) {
        setSwitchingProvider(false);
        abort.current = null;
      }
    }
  }
  async function previewOrder() {
    await action(async () => {
      const result = await api<Preview>("/orders/preview", token, {
        method: "POST",
        body: JSON.stringify({ delivery_address: address }),
      });
      setPreview(result);
    });
  }
  async function confirmOrder() {
    if (!preview) return;
    await action(async () => {
      const result = await api<Preview | Order>("/orders/place", token, {
        method: "POST",
        body: JSON.stringify({ confirmation_id: preview.confirmation_id }),
      });
      if (
        "additional_confirmation_required" in result &&
        result.additional_confirmation_required
      ) {
        setPreview(result);
        return;
      }
      setOrder(result as Order);
      setPreview(null);
      await refreshCart();
      setNotice("Your order was placed. Track the demo delivery below.");
    });
  }
  const locked = busy || streaming || switchingProvider;
  const chatDisabled =
    !token ||
    locked ||
    providerStatus === "loading" ||
    (providerStatus === "ready" &&
      !providers.some((p) => p.id === provider && p.available));
  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="/" aria-label="Twiggy Genie home">
          <span className="brand-mark">
            tg<span>✦</span>
          </span>
          <span>
            twiggy <b>genie</b>
            <small>GOOD FOOD. LESS BACK-AND-FORTH.</small>
          </span>
        </a>
        <nav aria-label="Main navigation">
          {(["operate", "explore", "orders"] as const).map((tab) => (
            <button
              key={tab}
              className={view === tab ? "nav-active" : ""}
              onClick={() => setView(tab)}
            >
              {tab === "operate"
                ? "Your table"
                : tab === "explore"
                  ? "Explore"
                  : "Orders"}
            </button>
          ))}
        </nav>
        <button className="account-button" onClick={() => setAccount(true)}>
          {profile
            ? profile.email?.split("@")[0] || "My preferences"
            : "Sign in / Join"}
          <Icon name="signin" />
        </button>
      </header>
      <div className="demo-strip">
        <span className="status-dot" /> STUDENT DEMO{" "}
        <span className="strip-divider">/</span> Real catalogue, simulated
        delivery. No payments collected.
        <span className="strip-end">
          Thoughtful choices. Explicit confirmation.
        </span>
      </div>
      <main className="workspace">
        <section className="main-panel">
          <div className="section-heading">
            <div>
              <p className="eyebrow">
                {view === "operate"
                  ? "01 / THE CONVERSATION"
                  : view === "explore"
                    ? "02 / THE NEIGHBOURHOOD"
                    : "03 / FROM KITCHEN TO DOOR"}
              </p>
              <h1>
                {view === "operate"
                  ? "Dinner, sorted."
                  : view === "explore"
                    ? "Find your next favourite."
                    : "Follow your food."}
              </h1>
            </div>
            <span className="location-tag">
              {profile?.city || "Set your city"} <span aria-hidden>⌖</span>
            </span>
          </div>
          {view === "operate" && (
            <div className="provider-control" aria-busy={switchingProvider}>
              <label htmlFor="chat-provider">AI provider</label>
              <select
                id="chat-provider"
                value={provider}
                disabled={!token || locked || providerStatus !== "ready"}
                aria-describedby="provider-help"
                onChange={(e) =>
                  void switchProvider(e.target.value as ChatProvider)
                }
              >
                {!providers.some((p) => p.id === provider) && (
                  <option value={provider} disabled>
                    {provider === "groq" ? "Groq" : "Gemini"}
                  </option>
                )}
                {providers.map((p) => (
                  <option key={p.id} value={p.id} disabled={!p.available}>
                    {p.name}
                    {!p.available ? " · not configured" : ""}
                  </option>
                ))}
              </select>
              <span id="provider-help" role="status">
                {!token
                  ? "Sign in to choose."
                  : switchingProvider
                    ? "Switching provider…"
                    : providerStatus === "loading"
                      ? "Checking configuration…"
                      : providerStatus === "unavailable"
                        ? "Provider selector unavailable. Chat is still available."
                        : !providers.some((p) => p.available)
                          ? "No AI provider is configured on the server."
                          : "Configured, not a quota guarantee. Switching never resends a message."}
              </span>
            </div>
          )}
          {!token && hydrated && (
            <div className="signin-note">
              <div>
                <b>A little about you. A better meal.</b>
                <p>
                  Sign in to browse your eligible dishes, save preferences and
                  order.
                </p>
              </div>
              <button className="primary" onClick={() => setAccount(true)}>
                Set your table
              </button>
            </div>
          )}
          {error && (
            <div className="alert error" role="alert">
              <span>{error}</span>
              <button aria-label="Dismiss error" onClick={() => setError("")}>
                ×
              </button>
            </div>
          )}
          {notice && (
            <div className="alert success" role="status">
              <span>{notice}</span>
              <button aria-label="Dismiss notice" onClick={() => setNotice("")}>
                ×
              </button>
            </div>
          )}
          {view === "operate" && (
            <>
              <div
                className="conversation"
                aria-live="polite"
                aria-busy={streaming}
              >
                {messages.length === 0 ? (
                  <div className="welcome">
                    <Icon name="dish" className="welcome-symbol" />
                    <p className="eyebrow">A SMALL QUESTION. A GOOD MEAL.</p>
                    <h2>
                      What are you
                      <br />
                      <em>in the mood for?</em>
                    </h2>
                    <p>
                      Tell me what sounds good. I’ll check your preferences,
                      <br className="desktop-break" /> find dishes, and help you
                      build your order.
                    </p>
                    <div className="prompt-list">
                      {starterPrompts.map((p, i) => (
                        <button
                          key={p}
                          disabled={chatDisabled}
                          onClick={() => void send(p)}
                        >
                          <span className="prompt-number">0{i + 1}</span>
                          {p}
                          <Icon name="chevron" />
                        </button>
                      ))}
                    </div>
                    <p className="fine-print">
                      Nothing gets ordered without your say-so.
                    </p>
                  </div>
                ) : (
                  messages.map((m) => (
                    <article key={m.id} className={`message ${m.role}`}>
                      <div className="message-label">
                        {m.role === "user" ? "YOU" : "GENIE"}
                        {m.role === "assistant" && <Icon name="dish" />}
                      </div>
                      <div className="message-body">
                        {m.text ||
                          (streaming
                            ? "Thinking…"
                            : "No text response received. Check the tool trace or try again.")}
                      </div>
                    </article>
                  ))
                )}
              </div>
              <details className="tool-trace">
                <summary>
                  <span className="trace-icon">⌘</span> Behind the answer{" "}
                  <span>
                    {traces.length
                      ? `${traces.length} tool calls`
                      : "Tool activity appears here"}
                  </span>
                </summary>
                <div className="trace-body">
                  {!traces.length ? (
                    <p>
                      No tool calls yet. Actual requests and results will appear
                      here.
                    </p>
                  ) : (
                    traces.map((t) => (
                      <details key={t.id}>
                        <summary>
                          {t.running ? "◌" : "✓"} {t.name}
                          <span>{t.running ? "Running" : "Complete"}</span>
                        </summary>
                        <h4>Input</h4>
                        <pre>{JSON.stringify(t.input ?? {}, null, 2)}</pre>
                        <h4>Output</h4>
                        <pre>
                          {t.running
                            ? "Waiting for backend…"
                            : JSON.stringify(t.output ?? null, null, 2)}
                        </pre>
                      </details>
                    ))
                  )}
                </div>
              </details>
              <form
                className="composer"
                onSubmit={(e) => {
                  e.preventDefault();
                  void send();
                }}
              >
                <label className="sr-only" htmlFor="message">
                  Message Genie
                </label>
                <textarea
                  id="message"
                  placeholder={
                    token
                      ? "Something comforting, vegetarian, under ₹500…"
                      : "Sign in to start a conversation…"
                  }
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  disabled={chatDisabled}
                  rows={2}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey) {
                      e.preventDefault();
                      void send();
                    }
                  }}
                />
                <div className="composer-bottom">
                  <span>Preferences checked. Choices stay yours.</span>
                  {streaming ? (
                    <button
                      type="button"
                      className="primary"
                      onClick={() => abort.current?.abort()}
                    >
                      Stop response
                    </button>
                  ) : (
                    <button
                      className="primary"
                      disabled={chatDisabled || !draft.trim()}
                      type="submit"
                    >
                      Send <Icon name="send" />
                    </button>
                  )}
                </div>
              </form>
            </>
          )}
          {view === "explore" && (
            <Explore
              token={token}
              profile={profile}
              onAdd={add}
              busy={locked}
            />
          )}
          {view === "orders" && (
            <div className="orders-panel">
              <div className="row">
                <h2>Your order history</h2>
                <button
                  className="text-button"
                  disabled={!token || busy}
                  onClick={() => void loadOrders()}
                >
                  Refresh ↻
                </button>
              </div>
              {historyError && (
                <p className="alert error" role="alert">
                  {historyError}
                </p>
              )}
              {!history.length && !historyError && (
                <div className="empty-state">
                  <Icon name="history" />
                  <h3>No orders to show yet.</h3>
                  <p>
                    {token
                      ? "Your placed orders will appear here."
                      : "Sign in to see your order history."}
                  </p>
                </div>
              )}
              {history.map((o) => (
                <button
                  key={o.order_id}
                  className="order-row"
                  onClick={() => {
                    setOrder(o);
                  }}
                >
                  <div>
                    <b>Order {o.order_id.slice(0, 8)}</b>
                    <small>
                      {o.created_at
                        ? new Date(o.created_at).toLocaleString()
                        : "Demo order"}
                    </small>
                  </div>
                  <span className="pill">{o.status.replaceAll("_", " ")}</span>
                  <b>{money(o.total)}</b>
                  <Icon name="chevron" />
                </button>
              ))}
            </div>
          )}
        </section>
        <aside className="cart-panel">
          <div className="cart-title">
            <p className="eyebrow">YOUR TABLE</p>
            <h2>
              The good stuff.<span>{cart?.items.length || 0}</span>
            </h2>
          </div>
          <div className="preference-summary">
            <span>
              {profile
                ? profile.diet === "nonveg"
                  ? "Non-vegetarian"
                  : profile.diet === "veg"
                    ? "Vegetarian"
                    : profile.diet === "jain"
                      ? "Jain"
                      : "Eggetarian"
                : "Your preferences"}
            </span>
            <button onClick={() => setAccount(true)}>
              {profile ? "Edit" : "Set up"}
            </button>
            {profile && (
              <small>
                {profile.allergens.length
                  ? `Avoiding: ${profile.allergens.join(", ")}`
                  : "No allergens saved"}{" "}
                · Budget {money(profile.budget)}
              </small>
            )}
          </div>
          {!cart?.items.length ? (
            <div className="cart-empty">
              <svg
                className="empty-cart-icon"
                viewBox="0 0 48 48"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
                focusable="false"
              >
                <path d="M7 9h5l5 23h22l5-17H14" />
                <circle cx="20" cy="39" r="2" />
                <circle cx="36" cy="39" r="2" />
              </svg>
              <h3>Your cart is empty.</h3>
              <p>
                Ask Genie for ideas or explore the menu. Your picks will land
                here.
              </p>
              <button
                className="text-button"
                onClick={() => setView("explore")}
              >
                Explore restaurants
              </button>
            </div>
          ) : (
            <div className="cart-items">
              {cart.items.map((item) => (
                <div className="cart-item" key={item.dish_id}>
                  <div className="row">
                    <b>{item.name}</b>
                    <span>{money(item.line_total)}</span>
                  </div>
                  <div className="row">
                    <span className="muted">{money(item.unit_price)} each</span>
                    <div className="stepper">
                      <button
                        disabled={locked || !!preview}
                        aria-label={`Decrease ${item.name}`}
                        onClick={() =>
                          void editCart(item.dish_id, item.quantity - 1)
                        }
                      >
                        −
                      </button>
                      <span>{item.quantity}</span>
                      <button
                        disabled={locked || !!preview}
                        aria-label={`Increase ${item.name}`}
                        onClick={() =>
                          void editCart(item.dish_id, item.quantity + 1)
                        }
                      >
                        +
                      </button>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          )}
          <div className="cart-footer">
            <div className="row total">
              <span>Order total</span>
              <b>{cart ? money(cart.total) : "—"}</b>
            </div>
            <p className="fine-print">
              Server-calculated total. No payment is taken in this demo.
            </p>
            {cart && !cart.within_budget && (
              <p className="budget-warning">
                This cart exceeds your saved budget.
              </p>
            )}
            <label htmlFor="address">Deliver to</label>
            <textarea
              id="address"
              rows={2}
              placeholder="Your full delivery address"
              value={address}
              onChange={(e) => {
                setAddress(e.target.value);
                setPreview(null);
              }}
              disabled={locked || !!preview}
            />
            <button
              className="primary full"
              disabled={
                !token ||
                !cart?.items.length ||
                !address.trim() ||
                locked ||
                !!preview
              }
              onClick={() => void previewOrder()}
            >
              Review order <Icon name="review" />
            </button>
            {!!cart?.items.length && (
              <button
                className="text-button full"
                disabled={locked || !!preview}
                onClick={() =>
                  void action(async () => {
                    await api("/cart", token, { method: "DELETE" });
                    setPreview(null);
                    await refreshCart();
                  })
                }
              >
                Clear cart
              </button>
            )}
            <p className="cart-note">Review first. Confirm second. Always.</p>
          </div>
          {order && (
            <section className="tracking" aria-live="polite">
              <p className="eyebrow">LIVE DEMO TRACKING</p>
              <div className="row">
                <h3>{order.status.replaceAll("_", " ")}</h3>
                <span>{money(order.total)}</span>
              </div>
              <p>Order {order.order_id.slice(0, 8)}</p>
              <div className="tracking-steps">
                {[
                  "placed",
                  "accepted",
                  "preparing",
                  "out_for_delivery",
                  "delivered",
                ].map((step, i) => (
                  <span
                    key={step}
                    title={step.replaceAll("_", " ")}
                    className={
                      [
                        "placed",
                        "accepted",
                        "preparing",
                        "out_for_delivery",
                        "delivered",
                      ].indexOf(order.status) >= i
                        ? "complete"
                        : ""
                    }
                  />
                ))}
              </div>
              <p className="fine-print">
                Accelerated simulation: delivery steps advance about every 15
                seconds, not a real courier.
              </p>
              {["placed", "accepted"].includes(order.status) && (
                <button
                  className="text-button danger"
                  disabled={locked}
                  onClick={() =>
                    void action(async () => {
                      const next = await api<Order>(
                        `/orders/${order.order_id}/cancel`,
                        token,
                        { method: "POST" },
                      );
                      setOrder(next);
                    })
                  }
                >
                  Cancel this order
                </button>
              )}
            </section>
          )}
        </aside>
      </main>
      <footer className="site-footer">
        <span>twiggy genie / a considered food-ordering demo</span>
        <span>ETAs are approximate, based on city-centre distance.</span>
      </footer>
      {account && (
        <div
          className="modal-backdrop"
          onClick={(e) => {
            if (e.target === e.currentTarget) setAccount(false);
          }}
        >
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="account-title"
          >
            <button
              className="close-modal"
              aria-label="Close account"
              onClick={() => setAccount(false)}
            >
              ×
            </button>
            <AccountForm
              token={token}
              profile={profile}
              onSuccess={signedIn}
              onLogout={signOut}
            />
          </section>
        </div>
      )}
      {preview && (
        <div className="modal-backdrop">
          <section
            className="modal confirmation"
            role="dialog"
            aria-modal="true"
            aria-labelledby="confirm-title"
          >
            <p className="eyebrow">ONE LAST LOOK</p>
            <h2 id="confirm-title">
              {preview.additional_confirmation_required
                ? "Please confirm once more."
                : "Ready when you are."}
            </h2>
            {preview.additional_confirmation_required && (
              <div className="alert warning" role="alert">
                {preview.warning ||
                  "This order is over ₹2,000. A separate, second confirmation is required before placement."}
              </div>
            )}
            <p>Nothing is placed until you confirm below.</p>
            <div className="preview-items">
              {(preview.items || cart?.items || []).map((item) => (
                <div className="row" key={item.dish_id}>
                  <span>
                    {item.quantity} × {item.name}
                  </span>
                  <b>{money(item.line_total)}</b>
                </div>
              ))}
            </div>
            <div className="row total">
              <span>Total</span>
              <b>{money(preview.total)}</b>
            </div>
            <p className="delivery-address">
              <b>Deliver to</b>
              <br />
              {preview.delivery_address || address}
            </p>
            {preview.expires_at && (
              <p className="fine-print">
                Review valid until{" "}
                {new Date(preview.expires_at).toLocaleTimeString()}.
              </p>
            )}
            <button
              className="primary full"
              disabled={locked}
              onClick={() => void confirmOrder()}
            >
              {busy
                ? "Confirming…"
                : preview.additional_confirmation_required
                  ? "Confirm high-value order"
                  : "Confirm & place order"}
            </button>
            <button
              className="text-button full"
              disabled={busy}
              onClick={() => setPreview(null)}
            >
              Back to my cart
            </button>
          </section>
        </div>
      )}
    </div>
  );
}
