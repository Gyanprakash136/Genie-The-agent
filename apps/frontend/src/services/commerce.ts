import { env } from '../lib/env';
import { apiRequest } from './apiClient';

export interface Conversation {
  conversation_id: string;
  title: string | null;
  agent_state: string;
  state_metadata?: Record<string, unknown> | null;
}
export interface Message {
  message_id: string;
  role: string;
  content: string;
}
export interface Cart {
  cart_version: number;
  restaurant_name: string | null;
  items: {
    item_id: string;
    dish_name: string;
    quantity: number;
    line_total_paise: number;
    rejection_reason: string | null;
  }[];
  total_paise: number;
  warnings: string[];
  effective_constraints: {
    effective_diet: string;
    effective_allergens: string[];
    max_budget_paise: number | null;
  } | null;
}
export interface Order {
  order_id: string;
  order_number: string;
  restaurant_name: string;
  status: string;
  total_paise: number;
  is_cancellable: boolean;
}
export interface StreamEvent {
  event_type: string;
  payload: Record<string, unknown>;
}

export function request<T>(token: string, path: string, init: RequestInit = {}): Promise<T> {
  return apiRequest<T>(path, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
      ...init.headers,
    },
  });
}

export async function streamTurn(
  token: string,
  id: string,
  content: string,
  confirm: boolean,
  onEvent: (event: StreamEvent) => void,
  signal: AbortSignal,
) {
  const response = await fetch(`${env.apiBaseUrl}/api/chat/conversations/${id}/messages`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify({ content, explicit_confirm: confirm }),
    signal,
  });
  if (!response.ok || !response.body) throw new Error(`Chat request failed (${response.status}).`);
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let complete = false;
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done }).replace(/\r\n/g, '\n');
    const frames = buffer.split('\n\n');
    buffer = frames.pop() ?? '';
    for (const frame of frames) {
      const data = frame
        .split('\n')
        .filter((line) => line.startsWith('data:'))
        .map((line) => line.slice(5).trimStart())
        .join('\n');
      if (!data) continue;
      const event = JSON.parse(data) as StreamEvent;
      if (event.event_type === 'turn_completed' || event.event_type === 'turn_failed')
        complete = true;
      onEvent(event);
    }
    if (done) break;
  }
  if (!complete)
    throw new Error(
      'The connection ended before the turn completed. Reload the conversation to check its status.',
    );
}
