import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState, type FormEvent } from 'react';
import { AuthPanel } from './components/AuthPanel';
import { Checkout } from './features/Checkout';
import { errorMessage } from './services/apiClient';
import { Tracking } from './features/Tracking';
import { Addresses, Notifications, Integrations } from './features/Account';
import { useSupabaseAuth } from './hooks/useSupabaseAuth';
import { fetchMe } from './services/authApi';
import {
  request,
  streamTurn,
  type Cart,
  type Conversation,
  type Message,
  type Order,
  type StreamEvent,
} from './services/commerce';
import './reference.css';
import './production.css';

type Recommendation = {
  dish_id: string;
  dish_name: string;
  restaurant_name: string;
  price_paise: number;
  estimated_eta_minutes: number;
  dietary_category: string;
  declared_allergens: string[] | null;
  reasons: string[];
};
const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
const money = (value: number) =>
  `₹${(value / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;
const tools = [
  'search_restaurants',
  'get_menu',
  'add_to_cart',
  'view_cart',
  'preview_order',
  'place_order',
  'track_order',
  'cancel_order',
  'set_order_constraints',
  'update_cart_item',
  'remove_from_cart',
];

function Shell() {
  const [route, setRoute] = useState(location.hash.slice(1) || 'home');
  const auth = useSupabaseAuth();
  const qc = useQueryClient();
  useEffect(() => {
    const change = () => setRoute(location.hash.slice(1) || 'home');
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  useEffect(() => {
    qc.clear();
  }, [auth.session?.user.id, qc]);
  const protectedRoute = route.startsWith('app');
  useEffect(() => {
    document.body.classList.toggle('in-app', protectedRoute);
    return () => {
      document.body.classList.remove('in-app');
    };
  }, [protectedRoute]);
  return (
    <>
      <header>
        <div className="bar">
          <a className="brand" href="#home">
            <span className="brandmark">♨</span> Twiggy
          </a>
          <nav className="glass" aria-label="Main navigation">
            <a href="#home" aria-current={route === 'home' ? 'page' : undefined}>
              Overview
            </a>
            <a href="#dev" aria-current={route === 'dev' ? 'page' : undefined}>
              Developers
            </a>
          </nav>
          <div className="right">
            <a className="action ghost" href={auth.session ? '#app/chat' : '#login'}>
              {auth.session ? 'Open Genie' : 'Sign in'}
            </a>
          </div>
        </div>
      </header>
      <main>
        {route === 'home' ? (
          <Home />
        ) : route === 'dev' ? (
          <Developer />
        ) : protectedRoute && auth.loading ? (
          <div className="page">
            <p>Restoring your session…</p>
          </div>
        ) : protectedRoute && !auth.session ? (
          <div className="page narrow">
            <h1>Welcome to Genie</h1>
            <p>Sign in to continue your conversation.</p>
            <AuthPanel />
          </div>
        ) : protectedRoute && auth.session ? (
          <AccountWorkspace
            key={auth.session.user.id}
            token={auth.session.access_token}
            route={route}
          />
        ) : (
          <div className="page narrow">
            <h1>Welcome to Genie</h1>
            <p>Sign in or create an account to get started.</p>
            <AuthPanel />
            {auth.session && (
              <a className="action accent" href="#app/chat">
                Continue to Genie
              </a>
            )}
          </div>
        )}
      </main>
    </>
  );
}
function Home() {
  const [draft, setDraft] = useState('');
  function submit(e: FormEvent) {
    e.preventDefault();
    if (!draft.trim()) return;
    sessionStorage.setItem('twiggyDraft', draft.trim());
    location.hash = 'app/chat';
  }
  return (
    <>
      <section className="stage">
        <div className="scene">
          <img src="/food/paneer.webp" alt="Illustrative paneer dish" />
        </div>
        <div className="intro">
          <h1>
            Dinner in <br />
            your words<span>.</span>
          </h1>
          <p>
            Tell Genie what you’re craving, your budget and any dietary needs. Sign in to start a
            conversation and review your meal before you order.
          </p>
          <form className="prompt glass" onSubmit={submit}>
            <span className="orb" />
            <input
              id="home-craving-input"
              name="craving"
              aria-label="Describe what you are craving"
              placeholder="Tell us what you’re craving…"
              maxLength={2000}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
            />
            <button className="round send" aria-label="Continue">
              →
            </button>
          </form>
          <div className="row chips">
            {['Something spicy', 'Vegetarian', 'Under ₹300'].map((x) => (
              <button className="chip" key={x} onClick={() => setDraft(x)}>
                {x}
              </button>
            ))}
          </div>
        </div>
        <div className="feature row">
          <div className="pick glass">
            <strong>Made for your cravings</strong>
            <small>Food photography is illustrative</small>
          </div>
        </div>
      </section>
      <section className="content">
        <div className="sectiontop">
          <h2>A little inspiration</h2>
        </div>
        <div className="menu">
          {['food0', 'food1', 'food2', 'food3'].map((image) => (
            <div className="menuitem" key={image}>
              <div className="thumb">
                <img
                  loading="lazy"
                  src={`/food/${image}.webp`}
                  alt="Illustrative food photography"
                />
              </div>
            </div>
          ))}
        </div>
      </section>
      <section className="content">
        <div className="devcall glass">
          <div>
            <span className="sub">For developers</span>
            <h2>
              One commerce backend.
              <br />
              11 MCP tools.
            </h2>
            <p>Explore the tool contracts, authentication and confirmation flow.</p>
          </div>
          <a className="action ghost" href="#dev">
            Developer documentation
          </a>
        </div>
      </section>
    </>
  );
}
function Developer() {
  return (
    <div className="page docs">
      <p className="eyebrow">TWIGGY FOR DEVELOPERS</p>
      <h1>Build with Genie.</h1>
      <p>Connect an MCP client to the same commerce services that power Genie.</p>
      <section className="glass panel">
        <h2>Quickstart</h2>
        <p>
          Connect an MCP client using Streamable HTTP at <code>/mcp</code> and an application-owned
          bearer token. Registered customers can manage tokens through the identity API.
        </p>
        <h3>Evaluation token</h3>
        <pre>{`POST /api/eval/token\nContent-Type: application/json\n\n{ "diet": "veg", "allergens": ["peanut"],\n  "city": "Bengaluru", "budget": 500 }\n\n→ { "token": "<opaque bearer token>" }`}</pre>
        <p>
          Each successful request creates an isolated evaluation customer. Keep bearer tokens
          secret.
        </p>
        <h3>Available tools</h3>
        <div className="toolgrid">
          {tools.map((tool) => (
            <code key={tool}>{tool}</code>
          ))}
        </div>
        <h3>Tool request and response guide</h3>
        <p>
          Arguments shown below are the fields inside the tool’s <code>params</code> object;{' '}
          <code>view_cart</code> has no parameters. These summaries are not exhaustive: obtain the
          authoritative typed schemas through MCP tool discovery.
        </p>
        <div className="toolguide">
          {[
            [
              'search_restaurants',
              'city?, cuisine?, dish_name?, diet?, allergens?, max_price_inr?, max_eta_minutes?, limit?',
              'city, total_matches, results[], warnings[]',
            ],
            [
              'get_menu',
              'restaurant_id, dish_name?, limit?, offset?',
              'restaurant_id, restaurant_name, items[], total_items',
            ],
            [
              'set_order_constraints',
              'diet?, additional_allergens?, max_budget_inr?, price_comparison?, max_eta_minutes?',
              'effective_diet, effective_allergens[], constraint_version, warnings[]',
            ],
            [
              'add_to_cart',
              'dish_id, quantity?, expected_cart_version?, idempotency_key?',
              'cart_version, items[], total_paise, warnings[]',
            ],
            [
              'view_cart',
              'no arguments',
              'cart_id, cart_version, items[], total_paise, effective_diet, warnings[]',
            ],
            [
              'update_cart_item',
              'item_or_dish_id, quantity, expected_cart_version?, idempotency_key?',
              'cart_version, items[], total_paise, warnings[]',
            ],
            [
              'remove_from_cart',
              'item_or_dish_id, expected_cart_version?, idempotency_key?',
              'cart_version, items[], total_paise, warnings[]',
            ],
            [
              'preview_order',
              'address_id?',
              'items[], total_paise, confirmation_id, confirmation_expires_at, requires_additional_approval',
            ],
            [
              'place_order',
              'confirmation_id, idempotency_key?',
              'status, order_id?, order_number?, total_paise, challenge_id?, second_confirmation_id?',
            ],
            [
              'track_order',
              'order_id',
              'status, total_paise, estimated_eta_minutes, status_history[]',
            ],
            [
              'cancel_order',
              'order_id, reason?',
              'status, cancelled_at, already_cancelled, message',
            ],
          ].map(([name, input, output]) => (
            <details key={name}>
              <summary>
                <code>{name}</code>
              </summary>
              <p>
                Input: <code>{input}</code>
              </p>
              <p>
                Output: <code>{output}</code>
              </p>
            </details>
          ))}
        </div>
        <h3>Illustrative execution inspector</h3>
        <pre>{`search_restaurants → eligible results
add_to_cart → cart version updated
preview_order → review total and expiry
[customer approval] → place_order
track_order → current status`}</pre>
        <p>
          This trace is illustrative and has not been executed here. Do not include confirmation
          credentials in logs or prompts.
        </p>
        <h3>Client configuration</h3>
        <p>
          In a client that supports remote Streamable HTTP and bearer authentication, configure the
          server URL as your deployment’s <code>/mcp</code> endpoint and use a scoped token issued
          from your account. Client setup varies; specific external clients have not been verified.
        </p>
        <h3>Confirmation and security</h3>
        <p>
          Preview the order and obtain explicit approval before placement. Orders above ₹2,000
          require a second approval. A client tool invocation alone is not independent proof of
          human consent. The backend enforces identity, dietary rules, cart state and confirmation
          validity.
        </p>
        <p>
          Client-specific installation and live integrations depend on client support and have not
          been verified here. Refer to the repository MCP documentation for typed schemas and
          examples.
        </p>
        <a href="https://modelcontextprotocol.io/" target="_blank" rel="noreferrer">
          Model Context Protocol documentation ↗
        </a>
      </section>
    </div>
  );
}
function AccountWorkspace({ token, route }: { token: string; route: string }) {
  const [client] = useState(
    () => new QueryClient({ defaultOptions: { queries: { retry: false } } }),
  );
  return (
    <QueryClientProvider client={client}>
      <Workspace token={token} route={route} />
    </QueryClientProvider>
  );
}
function Workspace({ token, route }: { token: string; route: string }) {
  const me = useQuery({ queryKey: ['profile'], queryFn: () => fetchMe(token) });
  if (me.isLoading) return <div className="page">Loading your profile…</div>;
  if (me.isError)
    return (
      <div className="page" role="alert">
        Could not load your profile. Check your connection and try again.{' '}
        <button onClick={() => void me.refetch()}>Retry</button>
      </div>
    );
  if (!me.data?.profile_completed || route === 'app/settings')
    return (
      <div className="page narrow">
        <a href="#app/chat">← Genie</a>
        <h1>{me.data?.profile_completed ? 'Your preferences' : 'Complete your profile'}</h1>
        <AuthPanel />
        {me.data?.profile_completed && (
          <>
            <Addresses token={token} />
            <Notifications token={token} />
            <Integrations token={token} />
          </>
        )}
        <p>
          <a href="#app/chat">Continue to Genie →</a>
        </p>
      </div>
    );
  return (
    <div className="workspace">
      <aside className="sidebar glass">
        <div className="sidehead">
          <span className="orb" />
          <strong>Genie</strong>
        </div>
        <a href="#app/chat">✦ &nbsp; Conversation</a>
        <a href="#app/orders">▤ &nbsp; Orders</a>
        <a href="#app/settings">⚙ &nbsp; Preferences</a>
        <a href="#dev">⌘ &nbsp; Developers</a>
      </aside>
      {route === 'app/orders' ? <Orders token={token} /> : <Chat token={token} />}
    </div>
  );
}
function Chat({ token }: { token: string }) {
  const qc = useQueryClient();
  const [id, setId] = useState<string | null>(null);
  const [input, setInput] = useState(() => sessionStorage.getItem('twiggyDraft') || '');
  const [pending, setPending] = useState(false);
  const [live, setLive] = useState('');
  const [activity, setActivity] = useState<string[]>([]);
  const [error, setError] = useState('');
  const [approval, setApproval] = useState(false);
  const [challengeId, setChallengeId] = useState<string | null>(null);

  const [checkout, setCheckout] = useState(false);
  const [cartError, setCartError] = useState('');
  const [cartBusy, setCartBusy] = useState(false);
  const [recommendations, setRecommendations] = useState<Recommendation[]>([]);
  const conversations = useQuery({
    queryKey: ['conversations'],
    queryFn: () => request<Conversation[]>(token, '/api/chat/conversations'),
  });
  const history = useQuery({
    queryKey: ['conversation', id],
    queryFn: () =>
      request<{ messages: Message[]; conversation: Conversation }>(
        token,
        `/api/chat/conversations/${id}`,
      ),
    enabled: !!id,
  });
  const cart = useQuery({
    queryKey: ['cart'],
    queryFn: () => request<Cart>(token, '/api/cart'),
  });
  async function send(content: string, confirm = false) {
    if (!content.trim() || pending) return;
    setPending(true);
    setError('');
    setLive('');
    setActivity([]);
    setApproval(false);
    setRecommendations([]);

    try {
      let current = id;
      if (!current) {
        const created = await request<Conversation>(token, '/api/chat/conversations', {
          method: 'POST',
          body: '{}',
        });
        current = created.conversation_id;
        setId(current);
        void qc.invalidateQueries({ queryKey: ['conversations'] });
      }
      setInput('');
      sessionStorage.removeItem('twiggyDraft');
      await streamTurn(
        token,
        current,
        content,
        confirm,
        (event: StreamEvent) => {
          if (
            event.event_type === 'assistant_text_delta' &&
            typeof event.payload.delta === 'string'
          )
            setLive((v) => v + event.payload.delta);
          if (event.event_type.startsWith('tool_call_'))
            setActivity((v) => [
              ...v,
              `${String(event.payload.tool_name || 'Tool')} · ${event.event_type.replace('tool_call_', '')}`,
            ]);
          if (
            event.event_type === 'recommendations_updated' &&
            Array.isArray(event.payload.results)
          )
            setRecommendations(event.payload.results as Recommendation[]);

          if (event.event_type === 'checkout_preview' || event.event_type === 'approval_required')
            setApproval(true);
          if (
            event.event_type === 'approval_required' &&
            typeof event.payload.challenge_id === 'string'
          )
            setChallengeId(event.payload.challenge_id);
          if (event.event_type === 'turn_failed')
            setError(
              `Genie could not complete this turn (${String(event.payload.error_code || 'unknown error')}).`,
            );
          if (event.event_type === 'order_placed') {
            setApproval(false);
            setChallengeId(null);
            setCheckout(false);
            void qc.invalidateQueries({ queryKey: ['orders'] });
          }
          if (['cart_updated', 'order_placed'].includes(event.event_type))
            void qc.invalidateQueries({ queryKey: ['cart'] });
        },
        new AbortController().signal,
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Unable to send message.');
    } finally {
      setPending(false);
      void qc.invalidateQueries({ queryKey: ['conversation'] });
      void qc.invalidateQueries({ queryKey: ['cart'] });
    }
  }
  async function changeCart(path: string, method: string, body: object) {
    setCartBusy(true);
    setCartError('');
    setCheckout(false);
    try {
      await request(token, path, { method, body: JSON.stringify(body) });
    } catch (e) {
      setCartError(errorMessage(e));
    } finally {
      await qc.invalidateQueries({ queryKey: ['cart'] });
      setCartBusy(false);
    }
  }
  const activeChallenge =
    challengeId ||
    (history.data?.conversation.agent_state === 'AWAITING_SECOND_APPROVAL' &&
    typeof history.data.conversation.state_metadata?.challenge_id === 'string'
      ? history.data.conversation.state_metadata.challenge_id
      : null);
  const awaiting =
    approval ||
    ['AWAITING_CONFIRMATION', 'AWAITING_SECOND_APPROVAL'].includes(
      history.data?.conversation.agent_state || '',
    );
  return (
    <>
      <section className="chatpanel">
        <div className="chathead">
          <div>
            <h2>
              Genie <span className="online">●</span>
            </h2>
            <small>{pending ? 'Genie is working…' : 'Your food, your way'}</small>
          </div>
          <button
            className="textbtn"
            onClick={() => {
              setId(null);
              setRecommendations([]);
              setCheckout(false);
              setLive('');
              setActivity([]);
              setApproval(false);
            }}
          >
            ＋ New conversation
          </button>
        </div>
        <div className="threads" aria-label="Conversation history">
          {conversations.data?.map((c) => (
            <button
              key={c.conversation_id}
              onClick={() => {
                setId(c.conversation_id);
                setChallengeId(null);
                setRecommendations([]);
                setCheckout(false);
                setLive('');
                setApproval(false);
              }}
              aria-pressed={id === c.conversation_id}
            >
              {c.title || 'Conversation'}
            </button>
          ))}
        </div>
        <div className="messages" aria-live="polite">
          {!id && (
            <div className="welcome">
              <h1>What sounds good?</h1>
              <p>Try a dish, a budget or a delivery time.</p>
            </div>
          )}
          {history.isLoading && id && <p>Loading conversation…</p>}
          {history.data?.messages.map((m) => (
            <div className={`bubble ${m.role === 'user' ? 'user' : ''}`} key={m.message_id}>
              {m.content}
            </div>
          ))}
          {pending && live && <div className="bubble">{live}</div>}
          {activity.length > 0 && (
            <details>
              <summary>Genie activity</summary>
              {activity.map((a, i) => (
                <p key={i}>{a}</p>
              ))}
            </details>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          {recommendations.length > 0 && (
            <div className="recommendations">
              {recommendations.map((dish) => (
                <article className="glass panel" key={dish.dish_id}>
                  <img src="/food/food1.webp" alt="Illustrative food photograph" loading="lazy" />
                  <h3>{dish.dish_name}</h3>
                  <p>
                    {dish.restaurant_name} · {money(dish.price_paise)} ·{' '}
                    {dish.estimated_eta_minutes} min estimated
                  </p>
                  <p>
                    {dish.dietary_category} · Allergens:{' '}
                    {dish.declared_allergens === null
                      ? 'unknown'
                      : dish.declared_allergens.join(', ') || 'none listed'}
                  </p>
                  <small>{dish.reasons.join(' · ')}</small>
                  <button
                    className="action ghost"
                    disabled={cartBusy}
                    onClick={() =>
                      void changeCart('/api/cart/items', 'POST', {
                        dish_id: dish.dish_id,
                        quantity: 1,
                      })
                    }
                  >
                    Add to cart
                  </button>
                </article>
              ))}
            </div>
          )}
          {activeChallenge && !pending && (
            <Checkout
              key={activeChallenge}
              token={token}
              conversationChallengeId={activeChallenge}
              close={() => setChallengeId(null)}
              onChallengeDecision={(approved) => {
                setChallengeId(null);
                void send(approved ? 'I confirm this order' : 'no', approved);
              }}
            />
          )}
          {awaiting && !activeChallenge && !pending && cart.data?.items.length !== 0 && (
            <p>Review and confirm your order using the order ticket.</p>
          )}
          {history.data?.conversation.state_metadata?.confirmation_recovery_required === true && (
            <p role="status">
              The previous confirmation is no longer available. Check order history and your cart,
              then request a fresh preview and approve it again.
            </p>
          )}
          {history.data?.conversation.agent_state === 'ORDER_PLACED' && (
            <p role="status">
              This conversation’s order was placed. <a href="#app/orders">View order status →</a>
            </p>
          )}
          {checkout && (
            <Checkout
              token={token}
              close={() => setCheckout(false)}
              onPlaced={() => {
                setApproval(false);
                void qc.invalidateQueries({ queryKey: ['conversation'] });
              }}
            />
          )}
        </div>
        <form
          className="prompt glass"
          onSubmit={(e) => {
            e.preventDefault();
            void send(input);
          }}
        >
          <span className="orb" />
          <input
            aria-label="Message Genie"
            placeholder="Message Genie…"
            value={input}
            maxLength={2000}
            onChange={(e) => setInput(e.target.value)}
          />
          <button
            className="round send"
            disabled={pending || !input.trim()}
            aria-label="Send message"
          >
            →
          </button>
        </form>
      </section>
      <aside className="ticket glass">
        <h2>Your order</h2>
        {cart.isLoading ? (
          <p>Loading your cart…</p>
        ) : cart.isError ? (
          <p role="alert">
            Could not load your cart. <button onClick={() => void cart.refetch()}>Retry</button>
          </p>
        ) : !cart.data?.items.length ? (
          <div className="empty">
            <strong>Your bag is empty</strong>
            <small>Ask Genie to find something delicious.</small>
          </div>
        ) : (
          <>
            <p>{cart.data.restaurant_name}</p>
            {cart.data.items.map((item) => (
              <div className="cartline" key={item.item_id}>
                <span>
                  {item.quantity} × {item.dish_name}
                  {item.rejection_reason && (
                    <small className="error">{item.rejection_reason}</small>
                  )}
                </span>
                <strong>{money(item.line_total_paise)}</strong>
                <div>
                  <button
                    disabled={cartBusy || item.quantity <= 1}
                    aria-label={`Decrease ${item.dish_name}`}
                    onClick={() =>
                      void changeCart(`/api/cart/items/${item.item_id}`, 'PATCH', {
                        quantity: item.quantity - 1,
                        expected_cart_version: cart.data?.cart_version,
                      })
                    }
                  >
                    −
                  </button>{' '}
                  <button
                    disabled={cartBusy}
                    aria-label={`Increase ${item.dish_name}`}
                    onClick={() =>
                      void changeCart(`/api/cart/items/${item.item_id}`, 'PATCH', {
                        quantity: item.quantity + 1,
                        expected_cart_version: cart.data?.cart_version,
                      })
                    }
                  >
                    ＋
                  </button>{' '}
                  <button
                    disabled={cartBusy}
                    onClick={() =>
                      void changeCart(`/api/cart/items/${item.item_id}`, 'PATCH', {
                        quantity: 0,
                        expected_cart_version: cart.data?.cart_version,
                      })
                    }
                  >
                    Remove
                  </button>
                </div>
              </div>
            ))}
            <div className="cartline total">
              <strong>Total</strong>
              <strong>{money(cart.data.total_paise)}</strong>
            </div>
            {cart.data.warnings.map((w) => (
              <p className="error" key={w}>
                {w}
              </p>
            ))}
            <button className="action accent" disabled={pending} onClick={() => setCheckout(true)}>
              Review order
            </button>
          </>
        )}
        {cartError && (
          <p role="alert" className="error">
            {cartError}
          </p>
        )}
        {cart.data?.effective_constraints && (
          <p className="muted">
            {cart.data.effective_constraints.effective_diet} · Avoid:{' '}
            {cart.data.effective_constraints.effective_allergens.join(', ') || 'none listed'}
          </p>
        )}
        <small>
          Totals and eligibility are provided by Twiggy. Payment and delivery are simulated.
        </small>
      </aside>
    </>
  );
}
function Orders({ token }: { token: string }) {
  const qc = useQueryClient();
  const [error, setError] = useState('');
  const [selected, setSelected] = useState<string | null>(null);
  const orders = useQuery({
    queryKey: ['orders'],
    queryFn: () => request<{ orders: Order[] }>(token, '/api/orders'),
    refetchInterval: 15000,
  });
  async function cancel(id: string) {
    try {
      await request(token, `/api/orders/${id}/cancel`, { method: 'POST', body: '{}' });
      void qc.invalidateQueries({ queryKey: ['orders'] });
    } catch {
      setError('Could not cancel this order. Its status may have changed.');
    }
  }
  return (
    <section className="page orderpage">
      <h1>Your orders</h1>
      <p>Order status is simulated and refreshed periodically.</p>
      {orders.isLoading && <p>Loading orders…</p>}
      {orders.isError && <p role="alert">Could not load orders.</p>}
      {error && <p role="alert">{error}</p>}
      {orders.data?.orders.length === 0 && <p>No orders yet.</p>}
      {orders.data?.orders.map((order) => (
        <article className="glass panel" key={order.order_id}>
          <div className="cartline">
            <strong>{order.restaurant_name}</strong>
            <span>{money(order.total_paise)}</span>
          </div>
          <p>
            {order.order_number} · {order.status.replaceAll('_', ' ')}
          </p>
          <button
            className="textbtn"
            onClick={() => setSelected(selected === order.order_id ? null : order.order_id)}
          >
            {selected === order.order_id ? 'Hide tracking' : 'Track order'}
          </button>
          {selected === order.order_id && <Tracking token={token} id={order.order_id} />}
          {order.is_cancellable && (
            <button
              className="action ghost"
              onClick={() => {
                if (window.confirm('Cancel this order?')) void cancel(order.order_id);
              }}
            >
              Cancel order
            </button>
          )}
        </article>
      ))}
    </section>
  );
}
export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <Shell />
    </QueryClientProvider>
  );
}
export default App;
