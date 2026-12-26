import { ApiClientError, apiRequest } from './apiClient';
import type { BackendHealthSnapshot, LivenessResponse, ReadinessResponse } from '../types/health';

function isReadinessResponse(value: unknown): value is ReadinessResponse {
  if (typeof value !== 'object' || value === null) {
    return false;
  }
  const record = value as Record<string, unknown>;
  const services = record.services;
  return (
    typeof record.status === 'string' &&
    typeof services === 'object' &&
    services !== null &&
    'postgresql' in services &&
    'redis' in services
  );
}

export async function fetchBackendHealth(): Promise<BackendHealthSnapshot> {
  const checkedAt = new Date().toISOString();

  let liveness: LivenessResponse | null = null;
  try {
    liveness = await apiRequest<LivenessResponse>('/health/live');
  } catch (err) {
    const message = err instanceof Error ? err.message : 'Unable to reach Twiggy Genie backend.';
    return {
      backendReachable: false,
      liveness: null,
      readiness: null,
      errorMessage: message,
      checkedAt,
    };
  }

  try {
    const readiness = await apiRequest<ReadinessResponse>('/health/ready');
    return {
      backendReachable: true,
      liveness,
      readiness,
      errorMessage: null,
      checkedAt,
    };
  } catch (err) {
    if (err instanceof ApiClientError && err.status === 503 && isReadinessResponse(err.payload)) {
      return {
        backendReachable: true,
        liveness,
        readiness: err.payload,
        errorMessage: null,
        checkedAt,
      };
    }

    const message = err instanceof Error ? err.message : 'Failed to inspect backend readiness.';
    return {
      backendReachable: true,
      liveness,
      readiness: null,
      errorMessage: message,
      checkedAt,
    };
  }
}
