import { env } from '../lib/env';

export class ApiClientError extends Error {
  public readonly status: number;
  public readonly payload: unknown;

  constructor(message: string, status: number, payload: unknown = null) {
    super(message);
    this.name = 'ApiClientError';
    this.status = status;
    this.payload = payload;
  }
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const url = `${env.apiBaseUrl}${path}`;
  const response = await fetch(url, {
    ...init,
    headers: {
      Accept: 'application/json',
      ...init?.headers,
    },
  });

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text) as unknown;
    } catch {
      parsed = text;
    }
  }

  if (!response.ok) {
    throw new ApiClientError(
      `Request to ${path} failed with status ${response.status}`,
      response.status,
      parsed,
    );
  }

  return parsed as T;
}

export function errorMessage(e: unknown): string {
  if (e instanceof ApiClientError) {
    const payload = e.payload as { error?: { message?: string } } | null;
    return payload?.error?.message || e.message;
  }
  return 'Connection interrupted. Check your orders and cart before trying again.';
}
