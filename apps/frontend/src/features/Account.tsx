import { useState, type FormEvent } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { request } from '../services/commerce';
import { errorMessage } from '../services/apiClient';

type Address = {
  id: string;
  label: string;
  address_line_1: string;
  address_line_2: string | null;
  landmark: string | null;
  city: string;
  postal_code: string | null;
  latitude: number;
  longitude: number;
  is_default: boolean;
};
type Notification = { notification_id: string; title: string; body: string; is_read: boolean };
type Token = {
  id: string;
  label: string | null;
  scopes: string[];
  expires_at: string;
  revoked_at: string | null;
};
const blank = {
  label: '',
  address_line_1: '',
  address_line_2: '',
  landmark: '',
  city: 'Bengaluru',
  postal_code: '',
  latitude: '',
  longitude: '',
  is_default: false,
};
export function Addresses({ token }: { token: string }) {
  const qc = useQueryClient();
  const [form, setForm] = useState(blank);
  const [edit, setEdit] = useState<string | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const list = useQuery({
    queryKey: ['addresses'],
    queryFn: () => request<Address[]>(token, '/api/me/addresses'),
  });
  async function mutate(path: string, method: string, body?: object) {
    setBusy(true);
    setError('');
    try {
      await request(token, path, { method, ...(body ? { body: JSON.stringify(body) } : {}) });
      await qc.invalidateQueries({ queryKey: ['addresses'] });
      await qc.invalidateQueries({ queryKey: ['cart'] });
      return true;
    } catch (e) {
      setError(errorMessage(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    if (!form.latitude.trim() || !form.longitude.trim()) {
      setError('Enter the latitude and longitude for this delivery address.');
      return;
    }
    const payload = {
      ...form,
      latitude: Number(form.latitude),
      longitude: Number(form.longitude),
      address_line_2: form.address_line_2 || null,
      landmark: form.landmark || null,
      postal_code: form.postal_code || null,
    };
    if (
      await mutate(
        edit ? `/api/me/addresses/${edit}` : '/api/me/addresses',
        edit ? 'PATCH' : 'POST',
        payload,
      )
    ) {
      setForm(blank);
      setEdit(null);
    }
  }
  return (
    <section className="glass panel account">
      <h2>Delivery addresses</h2>
      <p>
        Coordinates are required for delivery estimates; enter coordinates you know for this
        address.
      </p>
      {list.isLoading && <p>Loading addresses…</p>}
      {list.isError && (
        <p role="alert">
          Could not load addresses. <button onClick={() => void list.refetch()}>Retry</button>
        </p>
      )}
      {list.data?.length === 0 && <p>No saved addresses.</p>}
      {list.data?.map((a) => (
        <div className="account-row" key={a.id}>
          <strong>
            {a.label}
            {a.is_default ? ' · Default' : ''}
          </strong>
          <p>
            {a.address_line_1}, {a.city}
          </p>
          <button
            disabled={busy}
            onClick={() => {
              setEdit(a.id);
              setForm({
                label: a.label,
                address_line_1: a.address_line_1,
                address_line_2: a.address_line_2 || '',
                landmark: a.landmark || '',
                city: a.city,
                postal_code: a.postal_code || '',
                latitude: String(a.latitude),
                longitude: String(a.longitude),
                is_default: a.is_default,
              });
            }}
          >
            Edit
          </button>
          {!a.is_default && (
            <button
              disabled={busy}
              onClick={() =>
                void mutate(`/api/me/addresses/${a.id}`, 'PATCH', { is_default: true })
              }
            >
              Make default
            </button>
          )}
          <button
            disabled={busy}
            onClick={() => {
              if (window.confirm('Delete this address?'))
                void mutate(`/api/me/addresses/${a.id}`, 'DELETE');
            }}
          >
            Delete
          </button>
        </div>
      ))}
      <h3>{edit ? 'Edit address' : 'Add address'}</h3>
      <form onSubmit={(e) => void save(e)} className="account-form">
        {(
          [
            ['label', 'Label'],
            ['address_line_1', 'Address line 1'],
            ['address_line_2', 'Address line 2'],
            ['landmark', 'Landmark'],
            ['postal_code', 'Postal code'],
            ['latitude', 'Latitude'],
            ['longitude', 'Longitude'],
          ] as const
        ).map(([key, label]) => (
          <label key={key}>
            {label}
            <input
              id={`address-${key}`}
              name={key}
              required={['label', 'address_line_1', 'latitude', 'longitude'].includes(key)}
              type={key === 'latitude' || key === 'longitude' ? 'number' : 'text'}
              step={key === 'latitude' || key === 'longitude' ? 'any' : undefined}
              value={form[key]}
              onChange={(e) => setForm({ ...form, [key]: e.target.value })}
            />
          </label>
        ))}
        <label>
          City
          <select
            id="address-city"
            name="city"
            value={form.city}
            onChange={(e) => setForm({ ...form, city: e.target.value })}
          >
            {['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'].map((c) => (
              <option key={c}>{c}</option>
            ))}
          </select>
        </label>
        <label>
          <input
            id="address-is-default"
            name="is_default"
            type="checkbox"
            checked={form.is_default}
            onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
          />{' '}
          Default address
        </label>
        <button className="action accent" disabled={busy}>
          Save address
        </button>
        {edit && (
          <button
            type="button"
            onClick={() => {
              setEdit(null);
              setForm(blank);
            }}
          >
            Cancel editing
          </button>
        )}
      </form>
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </section>
  );
}
export function Notifications({ token }: { token: string }) {
  const qc = useQueryClient();
  const [error, setError] = useState('');
  const list = useQuery({
    queryKey: ['notifications'],
    queryFn: () => request<{ notifications: Notification[] }>(token, '/api/notifications'),
  });
  async function mark(id: string) {
    try {
      await request(token, `/api/notifications/${id}/read`, { method: 'PATCH' });
      await qc.invalidateQueries({ queryKey: ['notifications'] });
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  return (
    <section className="glass panel account">
      <h2>Notifications</h2>
      {list.isLoading && <p>Loading notifications…</p>}
      {list.isError && <p role="alert">Could not load notifications.</p>}
      {list.data?.notifications.length === 0 && <p>No notifications yet.</p>}
      {list.data?.notifications.map((n) => (
        <div className="account-row" key={n.notification_id}>
          <strong>{n.title}</strong>
          <p>{n.body}</p>
          {!n.is_read && <button onClick={() => void mark(n.notification_id)}>Mark read</button>}
        </div>
      ))}
      {error && <p role="alert">{error}</p>}
    </section>
  );
}
export function Integrations({ token }: { token: string }) {
  const qc = useQueryClient();
  const [label, setLabel] = useState('');
  const [issued, setIssued] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const list = useQuery({
    queryKey: ['mcp-tokens'],
    queryFn: () => request<Token[]>(token, '/api/auth/mcp-tokens'),
  });
  async function create(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    setIssued('');
    try {
      const result = await request<{ token: string }>(token, '/api/auth/mcp-tokens', {
        method: 'POST',
        body: JSON.stringify({ label: label.trim() || null }),
      });
      setIssued(result.token);
      setLabel('');
      await qc.invalidateQueries({ queryKey: ['mcp-tokens'] });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function revoke(id: string) {
    setBusy(true);
    try {
      await request(token, `/api/auth/mcp-tokens/${id}`, { method: 'DELETE' });
      await qc.invalidateQueries({ queryKey: ['mcp-tokens'] });
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <section className="glass panel account">
      <h2>External assistant tokens</h2>
      <p>Bearer tokens grant access to your commerce account. Share only with a trusted client.</p>
      <form onSubmit={(e) => void create(e)}>
        <label>
          Token label{' '}
          <input
            id="mcp-token-label"
            name="token_label"
            value={label}
            maxLength={100}
            onChange={(e) => setLabel(e.target.value)}
          />
        </label>{' '}
        <button className="action accent" disabled={busy}>
          Create token
        </button>
      </form>
      {issued && (
        <div role="status">
          <p>Copy this token now; it will not be shown again.</p>
          <code className="token-value">{issued}</code>
          <button onClick={() => setIssued('')}>Dismiss token</button>
        </div>
      )}
      {list.isLoading && <p>Loading tokens…</p>}
      {list.isError && <p role="alert">Could not load tokens.</p>}
      {list.data?.map((t) => (
        <div className="account-row" key={t.id}>
          <strong>{t.label || 'Unnamed token'}</strong>
          <p>{t.revoked_at ? 'Revoked' : `Expires ${new Date(t.expires_at).toLocaleString()}`}</p>
          <small>{t.scopes.join(', ')}</small>
          {!t.revoked_at && (
            <button
              disabled={busy}
              onClick={() => {
                if (window.confirm('Revoke this token?')) void revoke(t.id);
              }}
            >
              Revoke
            </button>
          )}
        </div>
      ))}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </section>
  );
}
