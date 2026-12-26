import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { type FormEvent, useEffect, useState } from 'react';

import { useSupabaseAuth } from '../hooks/useSupabaseAuth';
import { fetchMe, resolveUnverifiedAllergen, updateMyProfile } from '../services/authApi';
import type { DietType } from '../types/auth';

const DIET_OPTIONS: DietType[] = ['veg', 'jain', 'eggetarian', 'nonveg'];
const CITY_OPTIONS = ['Bengaluru', 'Chennai', 'Delhi', 'Hyderabad', 'Mumbai', 'Pune'];
const ALLERGEN_OPTIONS = ['dairy', 'gluten', 'soy', 'peanut', 'tree_nut', 'egg', 'shellfish'];

export function AuthPanel() {
  const { configured, session, loading, client } = useSupabaseAuth();
  const queryClient = useQueryClient();

  const [mode, setMode] = useState<'login' | 'signup'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [authNotice, setAuthNotice] = useState<string | null>(null);
  const [authError, setAuthError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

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
    setSubmitting(true);

    try {
      if (mode === 'signup') {
        const { data, error } = await client.auth.signUp({ email, password });
        if (error) {
          setAuthError(error.message);
        } else if (!data.session) {
          setAuthNotice('Check your email to verify your account before signing in.');
        }
      } else {
        const { error } = await client.auth.signInWithPassword({ email, password });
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

  if (!configured) {
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
        <h2 className="text-base font-semibold text-white">Customer Authentication</h2>
        <p className="mt-2 text-xs text-slate-400">
          Supabase Auth is not configured in this environment. Set{' '}
          <code className="text-slate-200">VITE_SUPABASE_URL</code> and{' '}
          <code className="text-slate-200">VITE_SUPABASE_PUBLISHABLE_KEY</code> to enable sign-up
          and login.
        </p>
      </section>
    );
  }

  if (loading) {
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
        <p className="text-sm text-slate-300">Restoring authentication session...</p>
      </section>
    );
  }

  if (!session) {
    return (
      <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-6">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-white">
            {mode === 'login' ? 'Customer Sign In' : 'Customer Sign Up'}
          </h2>
          <button
            type="button"
            onClick={() => {
              setMode(mode === 'login' ? 'signup' : 'login');
              setAuthError(null);
              setAuthNotice(null);
            }}
            className="text-xs font-medium text-amber-400 hover:text-amber-300"
          >
            {mode === 'login' ? 'Need an account? Sign up' : 'Have an account? Sign in'}
          </button>
        </div>

        <form onSubmit={(e) => void handleAuthSubmit(e)} className="mt-4 space-y-3">
          <input
            id="auth-email"
            name="email"
            type="email"
            aria-label="Email address"
            autoComplete="email"
            required
            placeholder="Email address"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <input
            id="auth-password"
            name="password"
            type="password"
            aria-label="Password"
            autoComplete={mode === 'signup' ? 'new-password' : 'current-password'}
            required
            minLength={6}
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white"
          />
          <button
            type="submit"
            disabled={submitting}
            className="rounded-lg bg-amber-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
          >
            {submitting ? 'Submitting...' : mode === 'login' ? 'Sign In' : 'Create Account'}
          </button>
        </form>

        {authNotice ? <p className="mt-3 text-xs text-emerald-300">{authNotice}</p> : null}
        {authError ? (
          <p role="alert" className="mt-3 text-xs text-rose-300">
            {authError}
          </p>
        ) : null}
      </section>
    );
  }

  return (
    <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-6 space-y-4">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-base font-semibold text-white">Authenticated Customer</h2>
          <p className="text-xs text-slate-400">{session.user.email}</p>
        </div>
        <button
          type="button"
          onClick={() => void handleLogout()}
          className="rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-800"
        >
          Log Out
        </button>
      </div>

      {meQuery.isLoading ? (
        <p className="text-xs text-slate-300">Synchronizing customer profile...</p>
      ) : meQuery.isError ? (
        <p role="alert" className="text-xs text-rose-300">
          Failed to load backend profile.
        </p>
      ) : (
        <div className="space-y-3 border-t border-slate-800 pt-4">
          <div className="flex items-center justify-between text-xs text-slate-300">
            <span>
              Profile status:{' '}
              <strong className="text-white">
                {meQuery.data?.profile_completed ? 'Complete' : 'Onboarding Required'}
              </strong>
            </span>
            {meQuery.data?.profile ? <span>v{meQuery.data.profile.version}</span> : null}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <label className="text-xs text-slate-300">
              Diet
              <select
                id="profile-diet"
                name="diet"
                value={diet}
                onChange={(e) => setDiet(e.target.value as DietType)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-white"
              >
                {DIET_OPTIONS.map((opt) => (
                  <option key={opt} value={opt}>
                    {opt}
                  </option>
                ))}
              </select>
            </label>
            <label className="text-xs text-slate-300">
              City
              <select
                id="profile-city"
                name="city"
                value={city}
                onChange={(e) => setCity(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-white"
              >
                {CITY_OPTIONS.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
            </label>
          </div>

          <label className="block text-xs text-slate-300">
            Default Budget (INR, optional)
            <input
              id="profile-budget-inr"
              name="default_budget_inr"
              type="number"
              min="0"
              step="1"
              value={budgetInr}
              onChange={(e) => setBudgetInr(e.target.value)}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-950 px-2.5 py-1.5 text-sm text-white"
            />
          </label>

          <div className="space-y-1">
            <span className="text-xs text-slate-300">Restricted Allergens</span>
            <div className="flex flex-wrap gap-2">
              {ALLERGEN_OPTIONS.map((item) => {
                const active = allergens.includes(item);
                return (
                  <button
                    key={item}
                    type="button"
                    aria-pressed={active}
                    onClick={() => toggleAllergen(item)}
                    className={`rounded-full px-2.5 py-1 text-xs ${
                      active
                        ? 'bg-amber-500 text-slate-950 font-semibold'
                        : 'border border-slate-700 text-slate-300'
                    }`}
                  >
                    {item}
                  </button>
                );
              })}
            </div>
          </div>

          {(meQuery.data?.profile?.unverified_allergens ?? []).length > 0 && (
            <section
              aria-labelledby="unverified-title"
              className="space-y-3 rounded-lg border border-amber-600 p-4"
            >
              <h3 id="unverified-title">Restrictions we cannot verify</h3>
              <p>
                Our catalogue cannot verify these ingredients. Ordering is blocked while these
                restrictions are active.
              </p>
              {meQuery.data?.profile?.unverified_allergens.map((item) => (
                <div key={item}>
                  <strong>{item}</strong>{' '}
                  <button
                    type="button"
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
                <div className="space-y-2">
                  <p>
                    Removing this restriction permits ordering even though the catalogue cannot
                    verify whether dishes contain {resolution}.
                  </p>
                  <label>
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
                  <div>
                    <button
                      type="button"
                      disabled={!confirmed || resolutionMutation.isPending}
                      onClick={() => resolutionMutation.mutate(resolution)}
                    >
                      Remove {resolution} restriction
                    </button>{' '}
                    <button
                      type="button"
                      onClick={() => {
                        setResolution(null);
                        setConfirmed(false);
                      }}
                    >
                      Keep restriction
                    </button>
                  </div>
                </div>
              )}
              {resolutionMutation.isError && (
                <p role="alert">Could not update this restriction. Please try again.</p>
              )}
            </section>
          )}

          {profileMutation.isError && (
            <p role="alert" className="text-rose-300">
              Could not save your profile. Check your entries and try again.
            </p>
          )}
          {profileMutation.isSuccess && <p role="status">Profile saved.</p>}
          <button
            type="button"
            disabled={profileMutation.isPending}
            onClick={() => profileMutation.mutate()}
            className="rounded-lg bg-amber-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
          >
            {profileMutation.isPending ? 'Saving...' : 'Save Profile'}
          </button>
        </div>
      )}
    </section>
  );
}
