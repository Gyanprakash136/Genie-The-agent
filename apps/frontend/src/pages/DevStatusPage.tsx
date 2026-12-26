import { AuthPanel } from '../components/AuthPanel';
import { StatusBadge } from '../components/StatusBadge';
import { useBackendHealth } from '../hooks/useBackendHealth';
import { env } from '../lib/env';
import type { DependencyState } from '../types/health';

function dependencyTone(
  state: DependencyState | undefined,
): 'success' | 'warning' | 'danger' | 'neutral' {
  switch (state) {
    case 'healthy':
      return 'success';
    case 'unconfigured':
      return 'warning';
    case 'unavailable':
      return 'danger';
    default:
      return 'neutral';
  }
}

export function DevStatusPage() {
  const { data, isLoading, isFetching, refetch } = useBackendHealth();

  const backendStatus = isLoading
    ? { label: 'checking', tone: 'neutral' as const }
    : data?.backendReachable
      ? {
          label: data.readiness?.status ?? 'reachable',
          tone:
            data.readiness?.status === 'ready'
              ? ('success' as const)
              : data.readiness?.status === 'degraded'
                ? ('warning' as const)
                : ('danger' as const),
        }
      : { label: 'unavailable', tone: 'danger' as const };

  const pgState = data?.readiness?.services.postgresql;
  const redisState = data?.readiness?.services.redis;

  return (
    <main className="min-h-screen bg-slate-950 px-6 py-12 text-slate-100">
      <div className="mx-auto max-w-2xl space-y-6">
        <header className="flex items-start justify-between gap-4 border-b border-slate-800 pb-6">
          <div>
            <p className="text-xs font-semibold uppercase tracking-widest text-amber-400">
              Phase 01 Foundation
            </p>
            <h1 className="mt-1 text-3xl font-bold tracking-tight text-white">Twiggy Genie</h1>
            <p className="mt-1 text-sm text-slate-400">
              Temporary development diagnostics &amp; service readiness monitor
            </p>
          </div>
          <span className="rounded-md border border-slate-800 bg-slate-900 px-3 py-1 font-mono text-xs text-slate-300">
            v{env.appVersion}
          </span>
        </header>

        <section
          aria-label="Service status"
          className="rounded-xl border border-slate-800 bg-slate-900/60 p-6 shadow-lg"
        >
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-semibold text-white">Platform Connectivity</h2>
              <p className="text-xs text-slate-400">Target API: {env.apiBaseUrl}</p>
            </div>
            <button
              type="button"
              onClick={() => void refetch()}
              disabled={isFetching}
              className="rounded-lg bg-amber-500 px-4 py-2 text-sm font-semibold text-slate-950 transition hover:bg-amber-400 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {isFetching ? 'Refreshing...' : 'Refresh'}
            </button>
          </div>

          {isLoading ? (
            <p className="mt-6 text-sm text-slate-300">Checking backend connectivity...</p>
          ) : (
            <dl className="mt-6 divide-y divide-slate-800">
              <div className="flex items-center justify-between py-3">
                <dt className="text-sm font-medium text-slate-300">Backend API</dt>
                <dd>
                  <StatusBadge label={backendStatus.label} tone={backendStatus.tone} />
                </dd>
              </div>
              <div className="flex items-center justify-between py-3">
                <dt className="text-sm font-medium text-slate-300">PostgreSQL</dt>
                <dd>
                  <StatusBadge label={pgState ?? 'unknown'} tone={dependencyTone(pgState)} />
                </dd>
              </div>
              <div className="flex items-center justify-between py-3">
                <dt className="text-sm font-medium text-slate-300">Redis</dt>
                <dd>
                  <StatusBadge label={redisState ?? 'unknown'} tone={dependencyTone(redisState)} />
                </dd>
              </div>
            </dl>
          )}

          {data?.errorMessage ? (
            <div
              role="alert"
              className="mt-4 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
            >
              {data.errorMessage}
            </div>
          ) : null}

          {data?.readiness?.status === 'degraded' ? (
            <div
              role="status"
              className="mt-4 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200"
            >
              Backend is operating in degraded mode: PostgreSQL is healthy, Redis is{' '}
              {data.readiness.services.redis}.
            </div>
          ) : null}
        </section>

        <AuthPanel />
      </div>
    </main>
  );
}
