import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiClientError, errorMessage } from '../services/apiClient';
import { request } from '../services/commerce';

type Item = {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price_paise: number;
  line_total_paise: number;
  allergens: string[] | null;
  dietary_category: string;
};
type Preview = {
  confirmation_id: string;
  restaurant_name: string;
  items: Item[];
  total_paise: number;
  estimated_eta_minutes: number;
  delivery_city: string;
  delivery_location_source: string;
  delivery_address_id?: string | null;
  confirmation_expires_at: string;
  requires_additional_approval: boolean;
  warnings: string[];
  effective_constraints: {
    effective_diet: string;
    restricted_allergens: string[];
    max_budget_paise: number | null;
  };
};
type Challenge = {
  challenge_id: string;
  restaurant_name: string;
  items: Item[];
  total_paise: number;
  status: string;
  expires_at: string;
};
type ErrorBody = {
  error?: {
    code?: string;
    message?: string;
    details?: { challenge_id?: string; second_confirmation_id?: string };
  };
};
const money = (n: number) => `₹${(n / 100).toLocaleString('en-IN', { maximumFractionDigits: 2 })}`;

export function Checkout({
  token,
  close,
  onPlaced,
  conversationChallengeId,
  onChallengeDecision,
}: {
  token: string;
  close: () => void;
  onPlaced?: () => void;
  conversationChallengeId?: string;
  onChallengeDecision?: (approved: boolean) => void;
}) {
  const qc = useQueryClient();
  const [preview, setPreview] = useState<Preview | null>(null);
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [secret, setSecret] = useState('');
  const [challengeId, setChallengeId] = useState('');
  const [address, setAddress] = useState('');
  const [previewAddress, setPreviewAddress] = useState('');
  const [addresses, setAddresses] = useState<
    {
      id: string;
      label: string;
      address_line_1: string;
      address_line_2?: string | null;
      city: string;
      postal_code?: string | null;
    }[]
  >([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [placed, setPlaced] = useState('');
  const [uncertain, setUncertain] = useState(false);
  const placeKeysRef = useRef<Record<string, string>>({});

  async function reconcile(confirmationId?: string): Promise<boolean> {
    if (!confirmationId) return false;
    try {
      const res = await request<{ status: 'placed' | 'not_placed'; order_number?: string | null }>(
        token,
        '/api/checkout/reconcile',
        {
          method: 'POST',
          body: JSON.stringify({ confirmation_id: confirmationId }),
        },
      );
      if (res.status === 'placed' && res.order_number) {
        setPlaced(res.order_number);
        setUncertain(false);
        setError('');
        setPreview(null);
        setChallenge(null);
        setSecret('');
        setChallengeId('');
        onPlaced?.();
        void qc.invalidateQueries({ queryKey: ['cart'] });
        void qc.invalidateQueries({ queryKey: ['orders'] });
        return true;
      }
    } catch {
      // Reconciliation failed; keep uncertain state so user can check manually.
    }
    return false;
  }
  useEffect(() => {
    if (!conversationChallengeId) return;
    let active = true;
    setBusy(true);
    void request<Challenge>(token, `/api/checkout/approvals/${conversationChallengeId}`)
      .then((value) => {
        if (active) setChallenge(value);
      })
      .catch((e) => {
        if (active) setError(errorMessage(e));
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, [token, conversationChallengeId]);
  async function start() {
    setBusy(true);
    setError('');
    try {
      const [p, a] = await Promise.all([
        request<Preview>(token, '/api/checkout/preview', {
          method: 'POST',
          body: JSON.stringify(address ? { address_id: address } : {}),
        }),
        request<typeof addresses>(token, '/api/me/addresses'),
      ]);
      setPreview(p);
      setAddresses(a);
      setPreviewAddress(address);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function place(confirmation: string) {
    setBusy(true);
    setError('');
    const idempotencyKey =
      placeKeysRef.current[confirmation] ||
      (placeKeysRef.current[confirmation] = crypto.randomUUID());
    try {
      const order = await request<{ order_number: string }>(token, '/api/checkout/place', {
        method: 'POST',
        body: JSON.stringify({
          confirmation_id: confirmation,
          idempotency_key: idempotencyKey,
        }),
      });
      setPlaced(order.order_number);
      onPlaced?.();
      setPreview(null);
      setChallenge(null);
      setSecret('');
      setChallengeId('');
      void qc.invalidateQueries({ queryKey: ['cart'] });
      void qc.invalidateQueries({ queryKey: ['orders'] });
    } catch (e) {
      const body = e instanceof ApiClientError ? (e.payload as ErrorBody | null)?.error : null;
      if (
        body?.code === 'SECOND_APPROVAL_REQUIRED' &&
        body.details?.challenge_id &&
        body.details.second_confirmation_id
      ) {
        setSecret(body.details.second_confirmation_id);
        setChallengeId(body.details.challenge_id);
        try {
          setChallenge(
            await request<Challenge>(token, `/api/checkout/approvals/${body.details.challenge_id}`),
          );
        } catch (err) {
          setError(errorMessage(err));
        }
      } else {
        if (!(e instanceof ApiClientError) || e.status >= 500) {
          const reconciled = await reconcile(confirmation);
          if (reconciled) return;
          setUncertain(true);
        }
        setError(errorMessage(e));
        if (
          body?.code &&
          [
            'CONFIRMATION_EXPIRED',
            'CONFIRMATION_INVALIDATED',
            'CONFIRMATION_INVALID',
            'APPROVAL_EXPIRED',
            'APPROVAL_DECLINED',
          ].includes(body.code)
        ) {
          setPreview(null);
          setChallenge(null);
          setSecret('');
          setChallengeId('');
        }
        if (body?.code === 'CONFIRMATION_ALREADY_USED' || body?.code === 'ORDER_ALREADY_PLACED')
          setUncertain(true);
      }
    } finally {
      setBusy(false);
    }
  }
  async function decide(approve: boolean) {
    if (!challenge) return;
    setBusy(true);
    setError('');
    try {
      await request(
        token,
        `/api/checkout/approvals/${challenge.challenge_id}/${approve ? 'approve' : 'decline'}`,
        { method: 'POST', body: '{}' },
      );
      if (conversationChallengeId) {
        onChallengeDecision?.(approve);
        return;
      }
      if (!approve) {
        setChallenge(null);
        setSecret('');
        setChallengeId('');
        setPreview(null);
        setError('Approval declined. Preview the order again to start over.');
      } else {
        setChallenge({ ...challenge, status: 'approved' });
      }
    } catch (e) {
      setError(errorMessage(e));
      if (!(e instanceof ApiClientError)) setUncertain(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="glass panel checkout" aria-label="Checkout review">
      <div className="cartline">
        <h2>Review your order</h2>
        <button onClick={close} aria-label="Close checkout">
          ✕
        </button>
      </div>
      {placed ? (
        <p role="status">
          Simulated order {placed} placed. <a href="#app/orders">Track your order →</a>
        </p>
      ) : (
        <>
          {!conversationChallengeId && !preview && !challenge && !uncertain && (
            <p>
              If a previous checkout was interrupted, check your order history before requesting a
              fresh preview.
            </p>
          )}
          {!conversationChallengeId && !preview && !challenge && !uncertain && (
            <button className="action accent" disabled={busy} onClick={() => void start()}>
              {busy ? 'Loading…' : 'Prepare checkout preview'}
            </button>
          )}
          {challengeId && !challenge && (
            <div>
              <p>
                Unable to load the additional approval. Your first approval has already been
                submitted.
              </p>
              <button
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  void request<Challenge>(token, `/api/checkout/approvals/${challengeId}`)
                    .then(setChallenge)
                    .catch((e) => setError(errorMessage(e)))
                    .finally(() => setBusy(false));
                }}
              >
                Reload challenge
              </button>
            </div>
          )}
          {preview && !challenge && !challengeId && (
            <>
              <p>{preview.restaurant_name}</p>
              {preview.items.map((i) => (
                <div className="cartline" key={i.dish_id}>
                  <span>
                    {i.quantity} × {i.dish_name}{' '}
                    <small>
                      {money(i.unit_price_paise)} each · {i.dietary_category} · Allergens:{' '}
                      {i.allergens === null ? 'unknown' : i.allergens.join(', ') || 'none listed'}
                    </small>
                  </span>
                  <strong>{money(i.line_total_paise)}</strong>
                </div>
              ))}
              <div className="cartline total">
                <strong>Total payable</strong>
                <strong>{money(preview.total_paise)}</strong>
              </div>
              {preview.delivery_address_id &&
              addresses.find((a) => a.id === preview.delivery_address_id) ? (
                <p>
                  Deliver to:{' '}
                  {addresses
                    .filter((a) => a.id === preview.delivery_address_id)
                    .map((a) =>
                      [a.label, a.address_line_1, a.address_line_2, a.city, a.postal_code]
                        .filter(Boolean)
                        .join(', '),
                    )}
                </p>
              ) : preview.delivery_address_id ||
                preview.delivery_location_source === 'default_address' ||
                preview.delivery_location_source === 'explicit_address' ? (
                <p role="alert">
                  Delivery address unavailable. Refresh the preview before confirming.
                </p>
              ) : (
                <p>
                  Delivery location: {preview.delivery_city} ({preview.delivery_location_source})
                </p>
              )}
              <label>
                Delivery location{' '}
                <select value={address} onChange={(e) => setAddress(e.target.value)}>
                  <option value="">
                    {preview.delivery_city} ({preview.delivery_location_source})
                  </option>
                  {addresses.map((a) => (
                    <option value={a.id} key={a.id}>
                      {a.label}: {a.address_line_1}, {a.city}
                    </option>
                  ))}
                </select>
              </label>
              {address && (
                <button className="textbtn" disabled={busy} onClick={() => void start()}>
                  Update preview for address
                </button>
              )}
              <p>Estimated arrival: {preview.estimated_eta_minutes} minutes (estimate)</p>
              <p>
                Diet: {preview.effective_constraints.effective_diet}; avoid{' '}
                {preview.effective_constraints.restricted_allergens.join(', ') || 'none listed'}
              </p>
              {preview.effective_constraints.max_budget_paise !== null && (
                <p>Order limit: {money(preview.effective_constraints.max_budget_paise)}</p>
              )}
              {preview.warnings.map((w) => (
                <p className="error" key={w}>
                  {w}
                </p>
              ))}
              <p>
                Confirmation expires {new Date(preview.confirmation_expires_at).toLocaleString()}.
              </p>
              {preview.requires_additional_approval && (
                <p>A separate second approval is required for this order.</p>
              )}
              <p>Payment and delivery are simulated.</p>
              <button className="action ghost" disabled={busy} onClick={close}>
                Edit order
              </button>{' '}
              <button
                className="action accent"
                disabled={
                  busy ||
                  uncertain ||
                  address !== previewAddress ||
                  Boolean(
                    (preview.delivery_address_id ||
                      preview.delivery_location_source === 'default_address' ||
                      preview.delivery_location_source === 'explicit_address') &&
                    (!preview.delivery_address_id ||
                      !addresses.some((a) => a.id === preview.delivery_address_id)),
                  )
                }
                onClick={() => void place(preview.confirmation_id)}
              >
                Confirm order
              </button>
            </>
          )}
          {challenge && (
            <>
              <h3>Additional approval</h3>
              <p>
                {challenge.restaurant_name} · {money(challenge.total_paise)}
              </p>
              <p>
                Status: {challenge.status} · Expires{' '}
                {new Date(challenge.expires_at).toLocaleString()}
              </p>
              {challenge.items.map((i) => (
                <p key={i.dish_id}>
                  {i.quantity} × {i.dish_name} · {money(i.line_total_paise)}
                </p>
              ))}
              {challenge.status === 'approved' && conversationChallengeId ? (
                <button
                  className="action accent"
                  disabled={busy || uncertain}
                  onClick={() => onChallengeDecision?.(true)}
                >
                  Complete approved order
                </button>
              ) : challenge.status === 'approved' ? (
                <button
                  className="action accent"
                  disabled={busy || uncertain}
                  onClick={() => void place(secret)}
                >
                  Place approved order
                </button>
              ) : challenge.status !== 'pending' ? (
                <p role="alert">
                  This approval is {challenge.status}. Check your order history and request a fresh
                  preview.
                </p>
              ) : (
                <>
                  <button
                    className="action ghost"
                    disabled={busy || uncertain}
                    onClick={() => void decide(false)}
                  >
                    Decline
                  </button>{' '}
                  <button
                    className="action accent"
                    disabled={busy || uncertain}
                    onClick={() => void decide(true)}
                  >
                    Approve this amount
                  </button>
                </>
              )}
            </>
          )}
          {error && (
            <p role="alert" className="error">
              {error}
            </p>
          )}
          {uncertain && (
            <div>
              <p>
                Do not submit again until you have checked order history. The last request may have
                succeeded. <a href="#app/orders">Check order history →</a> If no order was placed,
                return to your cart and request a fresh preview.
              </p>
              <button
                className="textbtn"
                disabled={busy}
                onClick={() => {
                  setBusy(true);
                  void reconcile(secret || preview?.confirmation_id).finally(() => setBusy(false));
                }}
              >
                Check order status
              </button>
            </div>
          )}
        </>
      )}
    </section>
  );
}
