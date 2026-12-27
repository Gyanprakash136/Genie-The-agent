import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { AuthPanel } from './components/AuthPanel';
import { Checkout } from './features/Checkout';
import { DeveloperPortal } from './features/developer-portal/DeveloperPortal';
import { ApiClientError, errorMessage } from './services/apiClient';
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
import { initialPortions } from './features/recommendationPortions';
import './reference.css';
import './production.css';

type Recommendation = {
  dish_id: string;
  restaurant_id: string;
  dish_name: string;
  restaurant_name: string;
  cuisine: string;
  is_open: boolean;
  dish_rating: number;
  spice_level: number;
  price_paise: number;
  estimated_eta_minutes: number;
  dietary_category: string;
  declared_allergens: string[] | null;
  reasons: string[];
};
type RecommendationSet = {
  results: Recommendation[];
  quantity?: number | null;
  reference_id: string;
};
const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
const money = (value: number) =>
  `₹${(value / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;

function Shell() {
  const [route, setRoute] = useState(() => {
    const hash = location.hash.slice(1);
    return hash.startsWith('dev/') ? 'dev' : hash || 'home';
  });
  const auth = useSupabaseAuth();
  const qc = useQueryClient();
  useEffect(() => {
    const change = () => {
      const hash = location.hash.slice(1);
      setRoute(hash.startsWith('dev/') ? 'dev' : hash || 'home');
    };
    window.addEventListener('hashchange', change);
    return () => window.removeEventListener('hashchange', change);
  }, []);
  useEffect(() => {
    qc.clear();
  }, [auth.session?.user.id, qc]);
  const protectedRoute = route.startsWith('app');
  const isAuthPage = route === 'login' || route === 'signup' || (protectedRoute && !auth.session);
  useEffect(() => {
    document.body.classList.toggle('in-app', protectedRoute && Boolean(auth.session));
    document.body.classList.toggle('auth-page', isAuthPage);
    return () => {
      document.body.classList.remove('in-app');
      document.body.classList.remove('auth-page');
    };
  }, [protectedRoute, auth.session, isAuthPage]);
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
            {isAuthPage ? (
              <a className="action ghost" href="#home">
                Overview
              </a>
            ) : (
              <a className="action ghost" href={auth.session ? '#app/chat' : '#login'}>
                {auth.session ? 'Open Genie' : 'Sign in'}
              </a>
            )}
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
          <AuthPanel initialMode="login" standalone />
        ) : protectedRoute && auth.session ? (
          <AccountWorkspace
            key={auth.session.user.id}
            token={auth.session.access_token}
            route={route}
          />
        ) : (
          <AuthPanel initialMode={route === 'signup' ? 'signup' : 'login'} standalone />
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
  return <DeveloperPortal />;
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
  if (!me.data?.profile_completed)
    return (
      <section className="authstage">
        <div className="authback" />
        <div className="authcard glass">
          <span className="orb" aria-hidden="true" />
          <h1>Make Genie yours.</h1>
          <p>Set your dietary profile, allergens, and delivery city once.</p>
          <AuthPanel embedded />
        </div>
      </section>
    );
  if (route === 'app/settings')
    return (
      <div className="page narrow">
        <a href="#app/chat">← Genie</a>
        <h1>Your preferences</h1>
        <AuthPanel embedded />
        <Addresses token={token} />
        <Notifications token={token} />
        <Integrations token={token} />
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
  const [referenceId, setReferenceId] = useState<string | null>(null);
  const [reviewEpoch, setReviewEpoch] = useState(0);
  const [quantities, setQuantities] = useState<Record<string, number | undefined>>({});
  const streamAbortRef = useRef<AbortController | null>(null);
  const streamThreadRef = useRef<string | null>(null);
  const activeThreadRef = useRef<string | null>(id);
  useEffect(() => {
    activeThreadRef.current = id;
    if (streamThreadRef.current !== id) {
      streamAbortRef.current?.abort();
      streamAbortRef.current = null;
      streamThreadRef.current = null;
    }
    setRecommendations([]);
    setReferenceId(null);
    setQuantities({});
    setLive('');
    setActivity([]);
    setError('');
  }, [id]);
  const conversations = useQuery({
    queryKey: ['conversations'],
    queryFn: () => request<Conversation[]>(token, '/api/chat/conversations'),
  });
  const history = useQuery({
    queryKey: ['conversation', id],
    queryFn: () =>
      request<{
        messages: Message[];
        conversation: Conversation;
        recommendations?: RecommendationSet | null;
      }>(token, `/api/chat/conversations/${id}?include_recommendations=true`),
    enabled: !!id,
  });
  useEffect(() => {
    if (pending || !history.data) return;
    const recs = history.data.recommendations;
    if (!recs) {
      setRecommendations([]);
      setReferenceId(null);
      setQuantities({});
      return;
    }
    if (recs.reference_id !== referenceId) {
      setRecommendations(recs.results);
      setReferenceId(recs.reference_id);
      setQuantities(initialPortions(recs.results, recs.quantity));
    }
  }, [pending, history.data, referenceId]);
  const cart = useQuery({
    queryKey: ['cart'],
    queryFn: () => request<Cart>(token, '/api/cart'),
  });
  async function send(content: string, confirm = false, refId?: string) {
    if (!content.trim() || pending) return;
    const normalized = content
      .toLowerCase()
      .replace(/[^\w\s]/g, '')
      .trim()
      .replace(/\s+/g, ' ');
    const approvalPhrases = new Set([
      'yes',
      'y',
      'confirm',
      'confirmed',
      'yes confirm',
      'yes please',
      'yes place the order',
      'place the order',
      'place order',
      'go ahead',
      'approve',
      'approved',
      'ok',
      'okay',
      'ok confirm',
      'proceed',
    ]);
    if (awaiting && (confirm || approvalPhrases.has(normalized)) && !deliveryReview.data) {
      setError('Verify the delivery location before approving. Request a new preview if needed.');
      return;
    }
    setPending(true);
    setError('');
    setLive('');
    setActivity([]);
    setApproval(false);

    try {
      let current = id;
      if (!current) {
        const created = await request<Conversation>(token, '/api/chat/conversations', {
          method: 'POST',
          body: '{}',
        });
        current = created.conversation_id;
        activeThreadRef.current = current;
        setId(current);
        void qc.invalidateQueries({ queryKey: ['conversations'] });
      }
      setInput('');
      sessionStorage.removeItem('twiggyDraft');
      const controller = new AbortController();
      streamAbortRef.current = controller;
      streamThreadRef.current = current;
      await streamTurn(
        token,
        current,
        content,
        confirm,
        (event: StreamEvent) => {
          if (activeThreadRef.current !== current) return;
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
          ) {
            const results = event.payload.results as Recommendation[];
            setRecommendations(results);
            setReferenceId(
              typeof event.payload.reference_id === 'string' ? event.payload.reference_id : null,
            );
            setQuantities(initialPortions(results, event.payload.quantity));
          }

          if (event.event_type === 'checkout_preview' || event.event_type === 'approval_required') {
            setApproval(true);
            setReviewEpoch((epoch) => epoch + 1);
          }
          if (
            event.event_type === 'approval_required' &&
            typeof event.payload.challenge_id === 'string'
          )
            setChallengeId(event.payload.challenge_id);
          if (event.event_type === 'turn_failed')
            setError(
              `Genie could not complete this turn (${String(event.payload.error_code || 'unknown error')}).`,
            );
          if (event.event_type === 'cart_updated' || event.event_type === 'order_placed') {
            setRecommendations([]);
            setReferenceId(null);
            setQuantities({});
          }
          if (event.event_type === 'order_placed') {
            setApproval(false);
            setChallengeId(null);
            setCheckout(false);
            void qc.invalidateQueries({ queryKey: ['orders'] });
          }
          if (['cart_updated', 'order_placed'].includes(event.event_type))
            void qc.invalidateQueries({ queryKey: ['cart'] });
        },
        controller.signal,
        refId,
      );
    } catch (e) {
      if (e instanceof DOMException && e.name === 'AbortError') return;
      if (e instanceof ApiClientError && e.status === 409) {
        setRecommendations([]);
        setReferenceId(null);
        setQuantities({});
        setError('These options have changed. Please search again.');
      } else {
        setError(e instanceof Error ? e.message : 'Unable to send message.');
      }
    } finally {
      setPending(false);
      void qc.invalidateQueries({ queryKey: ['conversations'] });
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
  const deliveryReview = useQuery({
    queryKey: ['delivery-review', id, history.data?.conversation.agent_state, reviewEpoch],
    queryFn: () =>
      request<{
        city: string;
        source: string;
        is_approximate: boolean;
        label: string | null;
        address_line_1: string | null;
        address_line_2: string | null;
        landmark: string | null;
        postal_code: string | null;
      }>(token, `/api/chat/conversations/${id}/delivery-review`),
    enabled: Boolean(id && awaiting && !pending),
    retry: false,
  });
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
              {recommendations.map((dish, index) => {
                const ordinals = ['first', 'second', 'third', 'fourth', 'fifth'];
                const uniqueRestaurants = Array.from(
                  new Set(recommendations.map((r) => r.restaurant_id)),
                );
                const restOrdinal =
                  ordinals[uniqueRestaurants.indexOf(dish.restaurant_id)] ?? 'first';
                const dishOrdinal = ordinals[index] ?? 'first';
                return (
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
                    <p>
                      {dish.cuisine} · Rating {dish.dish_rating}/5 ·{' '}
                      {dish.is_open ? 'Open' : 'Closed'}
                    </p>
                    <small>{dish.reasons.join(' · ')}</small>
                    <label>
                      Portions
                      <input
                        aria-label={`Portions of ${dish.dish_name}`}
                        type="number"
                        min={1}
                        max={50}
                        value={quantities[dish.dish_id] ?? ''}
                        placeholder="Choose portions"
                        onChange={(event) => {
                          const value = Number(event.target.value);
                          setQuantities((current) => ({
                            ...current,
                            [dish.dish_id]:
                              Number.isInteger(value) && value >= 1 && value <= 50
                                ? value
                                : undefined,
                          }));
                        }}
                      />
                    </label>
                    <button
                      className="action ghost"
                      disabled={pending || cartBusy || !quantities[dish.dish_id]}
                      onClick={() => {
                        const quantity = quantities[dish.dish_id];
                        if (quantity) {
                          void send(
                            `Add ${quantity} portion${quantity === 1 ? '' : 's'} of the ${dishOrdinal} one`,
                            false,
                            referenceId ?? undefined,
                          );
                        }
                      }}
                    >
                      Add to cart
                    </button>
                    <button
                      className="action ghost"
                      disabled={pending || cartBusy}
                      onClick={() =>
                        void send(
                          `Show the ${restOrdinal} restaurant's menu`,
                          false,
                          referenceId ?? undefined,
                        )
                      }
                    >
                      View menu
                    </button>
                  </article>
                );
              })}
            </div>
          )}
          {awaiting && !pending && (
            <section aria-label="Delivery address for this confirmation">
              {deliveryReview.isLoading ? (
                <p>Checking delivery address…</p>
              ) : deliveryReview.isError || !deliveryReview.data ? (
                <p role="alert">
                  Delivery address could not be verified. Review your cart and request a new
                  preview.
                </p>
              ) : deliveryReview.data.address_line_1 ? (
                <p>
                  Deliver to:{' '}
                  {[
                    deliveryReview.data.label,
                    deliveryReview.data.address_line_1,
                    deliveryReview.data.address_line_2,
                    deliveryReview.data.landmark,
                    deliveryReview.data.city,
                    deliveryReview.data.postal_code,
                  ]
                    .filter(Boolean)
                    .join(', ')}
                </p>
              ) : (
                <p>
                  Delivery location: {deliveryReview.data.city} (approximate city location; no saved
                  address).
                </p>
              )}
            </section>
          )}
          {activeChallenge && !pending && deliveryReview.data && (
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
