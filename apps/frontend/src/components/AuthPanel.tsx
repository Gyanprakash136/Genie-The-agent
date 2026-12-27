import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useEffect, useState } from 'react';

import { useSupabaseAuth } from '../hooks/useSupabaseAuth';
import { fetchMe, resolveUnverifiedAllergen, updateMyProfile } from '../services/authApi';
import type { DietType } from '../types/auth';

const DIET_OPTIONS: DietType[] = ['veg', 'jain', 'eggetarian', 'nonveg'];
const CITY_OPTIONS = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'];
const ALLERGEN_OPTIONS = ['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish'];

export interface AuthPanelProps {
  initialMode?: 'login' | 'signup';
  standalone?: boolean;
  embedded?: boolean;
}

export function AuthPanel({
  initialMode = 'login',
  standalone = false,
  embedded = false,
}: AuthPanelProps) {
  const { configured, session, loading, client } = useSupabaseAuth();
  const queryClient = useQueryClient();

  const [mode, setMode] = useState<'login' | 'signup'>(initialMode);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  useEffect(() => {
    setMode(initialMode);
    setAuthError(null);
    setAuthNotice(null);
  }, [initialMode]);

  const accessToken = session?.access_token ?? null;

  const meQuery = useQuery({
    queryKey: ['me', session?.user.id],
    queryFn: () => {
      if (!accessToken) {
        throw new Error('Missing access token');
      }
      return fetchMe(accessToken);
    },
    enabled: Boolean(accessToken),
    retry: false,
  });

  const [diet, setDiet] = useState<DietType>('veg');
  const [city, setCity] = useState('Bengaluru');
  const [budgetInr, setBudgetInr] = useState('');
  const [allergens, setAllergens] = useState<string[]>([]);
  const [resolution, setResolution] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);

  useEffect(() => {
    const profile = meQuery.data?.profile;
    if (profile) {
      setDiet(profile.diet);
      setCity(profile.city);
      setAllergens(profile.restricted_allergens);
      setBudgetInr(
        profile.default_budget_paise !== null ? String(profile.default_budget_paise / 100) : '',
      );
    }
  }, [meQuery.data?.profile]);

  useEffect(() => {
    if (
      standalone &&
      session &&
      meQuery.data?.profile_completed &&
      (meQuery.data.profile?.unverified_allergens ?? []).length === 0
    ) {
      window.location.hash = 'app/chat';
    }
  }, [
    standalone,
    session,
    meQuery.data?.profile_completed,
    meQuery.data?.profile?.unverified_allergens,
  ]);

  const profileMutation = useMutation({
    mutationFn: async () => {
      if (!accessToken) {
        throw new Error('Not authenticated');
      }
      const parsedBudget = budgetInr.trim() ? Math.round(Number(budgetInr) * 100) : null;
      return updateMyProfile(accessToken, {
        diet,
        city,
        restricted_allergens: allergens,
        default_budget_paise: parsedBudget,
      });
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['me', session?.user.id] });
      void queryClient.invalidateQueries({ queryKey: ['profile'] });
      void queryClient.invalidateQueries({ queryKey: ['cart'] });
      if (standalone) {
        window.location.hash = 'app/chat';
      }
    },
  });

  const resolutionMutation = useMutation({
    mutationFn: async (allergen: string) => {
      if (!accessToken) throw new Error('Not authenticated');
      return resolveUnverifiedAllergen(accessToken, allergen);
    },
    onSuccess: () => {
      setResolution(null);
      setConfirmed(false);
      void queryClient.invalidateQueries({ queryKey: ['me', session?.user.id] });
      void queryClient.invalidateQueries({ queryKey: ['profile'] });
      void queryClient.invalidateQueries({ queryKey: ['cart'] });
    },
  });

  const handleAuthSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!client) return;
    setAuthError(null);
    setAuthNotice(null);
    if (!email.trim()) {
      setAuthError('Please enter your email address.');
      return;
    }
    if (password.length < 6) {
      setAuthError('Password must be at least 6 characters.');
      return;
    }
    setSubmitting(true);

    try {
      if (mode === 'signup') {
        const { data, error } = await client.auth.signUp({ email: email.trim(), password });
        if (error) {
          setAuthError(error.message);
        } else if (!data.session) {
          setAuthNotice('Check your email to verify your account before signing in.');
        }
      } else {
        const { error } = await client.auth.signInWithPassword({
          email: email.trim(),
          password,
        });
        if (error) {
          setAuthError(error.message);
        }
      }
    } finally {
      setSubmitting(false);
    }
  };

  const handleLogout = async () => {
    if (!client) return;
    await client.auth.signOut();
    queryClient.removeQueries({ queryKey: ['me'] });
  };

  const toggleAllergen = (item: string) => {
    setAllergens((prev) =>
      prev.includes(item) ? prev.filter((a) => a !== item) : [...prev, item],
    );
  };

  const wrapStandalone = (card: React.ReactNode) => {
    if (!standalone) return card;
    return (
      <section className="authstage">
        <div className="authback" />
        <div className="authshell">
          <div className="authphoto glass">
            <img src="/food/paneer.webp" alt="Fresh Indian cuisine prepared to order" />
            <div className="authphoto-caption">
              <strong>Curated Indian kitchens, ordered by conversation.</strong>
              <span>
                Dietary guardrails, allergen checks, and transparent checkout in one workspace.
              </span>
            </div>
          </div>
          {card}
        </div>
      </section>
    );
  };

  if (!configured) {
    return wrapStandalone(
      <div className="authcard glass">
        <span className="orb" aria-hidden="true" />
        <h1>Authentication unavailable.</h1>
        <p>
          Supabase Auth is not configured in this environment. Set <code>VITE_SUPABASE_URL</code>{' '}
          and <code>VITE_SUPABASE_PUBLISHABLE_KEY</code> to enable sign-up and login.
        </p>
        <a className="backlink" href="#home">
          ← Back to overview
        </a>
      </div>,
    );
  }

  if (loading) {
    return wrapStandalone(
      <div className="authcard glass" role="status">
        <span className="orb" aria-hidden="true" />
        <h1>Restoring session…</h1>
        <p>Checking your saved authentication state.</p>
      </div>,
    );
  }

  if (!session) {
    return wrapStandalone(
      <div className="authcard glass">
        <span className="orb" aria-hidden="true" />
        {authNotice ? (
          <>
            <h1>Check your inbox.</h1>
            <p className="auth-notice" role="status">
              {authNotice}
            </p>
            <button
              type="button"
              className="action accent authsubmit"
              onClick={() => {
                setMode('login');
                setAuthNotice(null);
                setAuthError(null);
              }}
            >
              Return to Sign In
            </button>
          </>
        ) : (
          <>
            <h1>{mode === 'login' ? 'Welcome back.' : 'Your table awaits.'}</h1>
            <p>
              {mode === 'login'
                ? 'Sign in to continue with Genie.'
                : 'Create your Twiggy Genie account.'}
            </p>

            <form onSubmit={(e) => void handleAuthSubmit(e)} className="stack">
              <label htmlFor="auth-email">
                Email address
                <input
                  id="auth-email"
                  name="email"
                  type="email"
                  autoComplete="email"
                  required
                  placeholder="you@example.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
              </label>

              <label htmlFor="auth-password">
                Password
                <div className="password-field">
                  <input
                    id="auth-password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
                    required
                    minLength={6}
                    placeholder="At least 6 characters"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                  <button
                    type="button"
                    className="pw-toggle"
                    aria-pressed={showPassword}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    onClick={() => setShowPassword((prev) => !prev)}
                  >
                    {showPassword ? 'Hide' : 'Show'}
                  </button>
                </div>
              </label>

              {authError ? (
                <p role="alert" className="auth-error">
                  {authError}
                </p>
              ) : null}

              <button type="submit" disabled={submitting} className="action accent authsubmit">
                {submitting
                  ? mode === 'login'
                    ? 'Signing in...'
                    : 'Creating account...'
                  : mode === 'login'
                    ? 'Sign In'
                    : 'Create Account'}
              </button>
            </form>

            <div className="authswitch">
              {mode === 'login' ? 'New to Twiggy? ' : 'Already have an account? '}
              <button
                type="button"
                className="authswitch-btn"
                onClick={() => {
                  setMode(mode === 'login' ? 'signup' : 'login');
                  setAuthError(null);
                  setAuthNotice(null);
                }}
              >
                {mode === 'login' ? 'Need an account? Sign up' : 'Have an account? Sign in'}
              </button>
            </div>
          </>
        )}

        <a className="backlink" href="#home">
          ← Back to overview
        </a>
      </div>,
    );
  }

  const containerClass = standalone
    ? 'authcard glass profileform stack'
    : embedded
      ? 'glass panel account profileform stack'
      : 'glass panel account profileform stack';

  return wrapStandalone(
    <section className={containerClass}>
      <div className="profile-head">
        <div>
          <h2>Dietary profile</h2>
          <p>{session.user.email}</p>
        </div>
        <button type="button" className="action ghost" onClick={() => void handleLogout()}>
          Log Out
        </button>
      </div>

      {meQuery.isLoading ? (
        <p>Synchronizing customer profile…</p>
      ) : meQuery.isError ? (
        <p role="alert" className="auth-error">
          Failed to load backend profile.
        </p>
      ) : (
        <div className="stack">
          <div className="profile-status">
            <span>
              Profile status:{' '}
              <strong>
                {meQuery.data?.profile_completed ? 'Complete' : 'Onboarding Required'}
              </strong>
            </span>
            {meQuery.data?.profile ? <span>v{meQuery.data.profile.version}</span> : null}
          </div>

          <div className="profile-grid">
            <label htmlFor="profile-diet">
              Diet
              <select
                id="profile-diet"
                name="diet"
                value={diet}
                onChange={(e) => setDiet(e.target.value as DietType)}
              >
                {DIET_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </label>
            <label htmlFor="profile-city">
              City
              <select
                id="profile-city"
                name="city"
                value={city}
                onChange={(e) => setCity(e.target.value)}
              >
                {CITY_OPTIONS.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <label htmlFor="profile-budget-inr">
            Default Budget (INR, optional)
            <input
              id="profile-budget-inr"
              name="default_budget_inr"
              type="number"
              min="0"
              step="1"
              placeholder="e.g. 500"
              value={budgetInr}
              onChange={(e) => setBudgetInr(e.target.value)}
            />
          </label>

          <fieldset>
            <legend>Restricted Allergens</legend>
            <div className="checks">
              {ALLERGEN_OPTIONS.map((item) => {
                const active = allergens.includes(item);
                return (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleAllergen(item)}
                    className={active ? 'action accent' : 'action ghost'}
                  >
                    {item.replace('_', ' ')}
                  </button>
                );
              })}
            </div>
          </fieldset>

          {(meQuery.data?.profile?.unverified_allergens ?? []).length > 0 && (
            <section aria-labelledby="unverified-title" className="auth-error stack">
              <h3 id="unverified-title">Restrictions we cannot verify</h3>
              <p>
                Our catalogue cannot verify these ingredients. Ordering is blocked while these
                restrictions are active.
              </p>
              {meQuery.data?.profile?.unverified_allergens.map((item) => (
                <div key={item} className="row">
                  <strong>{item}</strong>
                  <button
                    type="button"
                    className="action ghost"
                    onClick={() => {
                      setResolution(item);
                      setConfirmed(false);
                      resolutionMutation.reset();
                    }}
                  >
                    Review restriction
                  </button>
                </div>
              ))}
              {resolution && (
                <div className="stack">
                  <p>
                    Removing this restriction permits ordering even though the catalogue cannot
                    verify whether dishes contain {resolution}.
                  </p>
                  <label htmlFor="unverified-allergen-confirm">
                    <input
                      id="unverified-allergen-confirm"
                      name="confirm_unverified_allergen"
                      type="checkbox"
                      checked={confirmed}
                      onChange={(e) => setConfirmed(e.target.checked)}
                    />{' '}
                    I no longer need to avoid {resolution} and understand this restriction will be
                    removed.
                  </label>
                  <div className="row">
                    <button
                      type="button"
                      className="action accent"
                      disabled={!confirmed || resolutionMutation.isPending}
                      onClick={() => resolutionMutation.mutate(resolution)}
                    >
                      Remove {resolution} restriction
                    </button>
                    <button
                      type="button"
                      className="action ghost"
                      onClick={() => {
                        setResolution(null);
                        setConfirmed(false);
                      }}
                    >
                      Keep restriction
                    </button>
                  </div>
                  {resolutionMutation.isError && (
                    <p role="alert" className="auth-error">
                      Could not update restriction.
                    </p>
                  )}
                </div>
              )}
            </section>
          )}

          <div className="row">
            <button
              type="button"
              disabled={profileMutation.isPending}
              onClick={() => profileMutation.mutate()}
              className="action accent"
            >
              {profileMutation.isPending ? 'Saving...' : 'Save Profile'}
            </button>
            <a className="action ghost" href="#app/chat">
              Open Genie →
            </a>
          </div>

          {profileMutation.isSuccess ? (
            <p className="auth-notice" role="status">
              Profile saved.
            </p>
          ) : null}
          {profileMutation.isError ? (
            <p role="alert" className="auth-error">
              {(profileMutation.error as Error).message}
            </p>
          ) : null}
        </div>
      )}
    </section>,
  );
}
