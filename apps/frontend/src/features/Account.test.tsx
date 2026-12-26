import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { request } from '../services/commerce';
import { Addresses, Notifications } from './Account';
vi.mock('../services/commerce', () => ({ request: vi.fn() }));
function renderAccount(component: React.ReactNode) {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      {component}
    </QueryClientProvider>,
  );
}
describe('customer settings (mocked API)', () => {
  beforeEach(() => vi.resetAllMocks());
  it('creates a saved address using entered coordinates', async () => {
    vi.mocked(request).mockResolvedValue([] as never);
    renderAccount(<Addresses token="test" />);
    const user = userEvent.setup();
    await user.type(screen.getByLabelText('Label'), 'Home');
    await user.type(screen.getByLabelText('Address line 1'), '123 Main Street');
    await user.type(screen.getByLabelText('Latitude'), '12.9');
    await user.type(screen.getByLabelText('Longitude'), '77.6');
    await user.click(screen.getByRole('button', { name: 'Save address' }));
    expect(
      vi
        .mocked(request)
        .mock.calls.some(
          ([, path, init]) =>
            path === '/api/me/addresses' &&
            init?.method === 'POST' &&
            JSON.parse(String(init.body)).latitude === 12.9,
        ),
    ).toBe(true);
  });
  it('marks a notification read', async () => {
    vi.mocked(request).mockResolvedValue({
      notifications: [
        { notification_id: 'n1', title: 'Order update', body: 'Ready', is_read: false },
      ],
    } as never);
    renderAccount(<Notifications token="test" />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Mark read' }));
    expect(
      vi
        .mocked(request)
        .mock.calls.some(
          ([, path, init]) => path === '/api/notifications/n1/read' && init?.method === 'PATCH',
        ),
    ).toBe(true);
  });
});
