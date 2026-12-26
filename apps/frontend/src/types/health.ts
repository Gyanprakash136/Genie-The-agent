export type DependencyState = 'healthy' | 'unconfigured' | 'unavailable';

export type ReadinessState = 'ready' | 'degraded' | 'unavailable';

export interface LivenessResponse {
  status: 'alive';
}

export interface ReadinessResponse {
  status: ReadinessState;
  services: {
    postgresql: DependencyState;
    redis: DependencyState;
  };
}

export interface BackendHealthSnapshot {
  backendReachable: boolean;
  liveness: LivenessResponse | null;
  readiness: ReadinessResponse | null;
  errorMessage: string | null;
  checkedAt: string;
}
