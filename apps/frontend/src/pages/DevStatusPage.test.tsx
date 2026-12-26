import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { DevStatusPage } from './DevStatusPage';

function renderWithQueryClient() {
  const client = new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
      },
    },
  });

  return render(
    <QueryClientProvider client={client}>
      <DevStatusPage />
    </QueryClientProvider>,
  );
}

describe('DevStatusPage', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('renders loading state before health check resolves', () => {
    vi.spyOn(globalThis, 'fetch').mockImplementation(() => new Promise(() => undefined));

    renderWithQueryClient();

    expect(screen.getByText('Twiggy Genie')).toBeInTheDocument();
    expect(screen.getByText(/Checking backend connectivity/i)).toBeInTheDocument();
  });

  it('renders healthy backend state when liveness and readiness succeed', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: 'alive' }), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            status: 'ready',
            services: { postgresql: 'healthy', redis: 'healthy' },
          }),
          { status: 200 },
        ),
      );

    renderWithQueryClient();

    await waitFor(() => {
      expect(screen.getByText('ready')).toBeInTheDocument();
    });
    expect(screen.getAllByText('healthy')).toHaveLength(2);
  });

  it('renders degraded state when redis is unavailable', async () => {
    vi.spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: 'alive' }), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            status: 'degraded',
            services: { postgresql: 'healthy', redis: 'unavailable' },
          }),
          { status: 200 },
        ),
      );

    renderWithQueryClient();

    await waitFor(() => {
      expect(screen.getByText('degraded')).toBeInTheDocument();
    });
    expect(screen.getByText(/operating in degraded mode/i)).toBeInTheDocument();
  });

  it('renders unavailable state when backend is unreachable and supports refresh', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new Error('Network down'))
      .mockResolvedValueOnce(new Response(JSON.stringify({ status: 'alive' }), { status: 200 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            status: 'ready',
            services: { postgresql: 'healthy', redis: 'healthy' },
          }),
          { status: 200 },
        ),
      );

    renderWithQueryClient();

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent('Network down');
    });

    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /refresh/i }));

    await waitFor(() => {
      expect(screen.getByText('ready')).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledTimes(3);
  });
});
