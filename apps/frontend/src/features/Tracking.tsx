import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { env } from '../lib/env';
import { request } from '../services/commerce';
type TrackingData = {
  status: string;
  estimated_eta_minutes: number;
  status_history: { event_id: string; new_status: string; created_at: string }[];
};
export function Tracking({ token, id }: { token: string; id: string }) {
  const [connection, setConnection] = useState('Connecting');
  const details = useQuery({
    queryKey: ['tracking', id],
    queryFn: () => request<TrackingData>(token, `/api/orders/${id}`),
  });
  const refresh = details.refetch;
  useEffect(() => {
    const abort = new AbortController();
    let cursor = '';
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function connect() {
      try {
        const response = await fetch(`${env.apiBaseUrl}/api/orders/${id}/events`, {
          headers: {
            Authorization: `Bearer ${token}`,
            Accept: 'text/event-stream',
            ...(cursor ? { 'Last-Event-ID': cursor } : {}),
          },
          signal: abort.signal,
        });
        if (!response.ok || !response.body) throw new Error('stream unavailable');
        setConnection('Live');
        const reader = response.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        while (!abort.signal.aborted) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true }).replace(/\r\n/g, '\n');
          const frames = buffer.split('\n\n');
          buffer = frames.pop() || '';
          for (const frame of frames) {
            const eventId = frame
              .split('\n')
              .find((line) => line.startsWith('id:'))
              ?.slice(3)
              .trim();
            if (eventId && /^\d+$/.test(eventId)) {
              cursor = eventId;
              void refresh();
            }
          }
        }
      } catch {
        if (abort.signal.aborted) return;
      }
      if (!abort.signal.aborted) {
        setConnection('Reconnecting');
        void refresh();
        timer = setTimeout(() => void connect(), 3000);
      }
    }
    void connect();
    return () => {
      abort.abort();
      if (timer) clearTimeout(timer);
    };
  }, [id, token, refresh]);
  return (
    <div>
      <p>
        {connection} · {details.data?.status.replaceAll('_', ' ')}{' '}
        {details.data && `· approximately ${details.data.estimated_eta_minutes} min`}
      </p>
      {details.isError && <p role="alert">Could not load tracking details.</p>}
      <ol>
        {details.data?.status_history.map((event) => (
          <li key={event.event_id}>
            {event.new_status.replaceAll('_', ' ')} · {new Date(event.created_at).toLocaleString()}
          </li>
        ))}
      </ol>
    </div>
  );
}
