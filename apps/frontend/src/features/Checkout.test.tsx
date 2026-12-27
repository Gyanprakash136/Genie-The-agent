import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClientError } from '../services/apiClient';
import { request } from '../services/commerce';
import { Checkout } from './Checkout';
vi.mock('../services/commerce', () => ({ request: vi.fn() }));
const preview = {
  confirmation_id: 'first-secret',
  restaurant_name: 'Kitchen',
  items: [
    {
      dish_id: 'D1',
      dish_name: 'Dish',
      quantity: 1,
      unit_price_paise: 210000,
      line_total_paise: 210000,
      allergens: [],
      dietary_category: 'veg',
    },
  ],
  total_paise: 210000,
  estimated_eta_minutes: 20,
  delivery_city: 'Pune',
  delivery_location_source: 'city',
  confirmation_expires_at: '2030-01-01T00:00:00Z',
  requires_additional_approval: true,
  warnings: [],
  effective_constraints: {
    effective_diet: 'veg',
    restricted_allergens: ['peanut'],
    max_budget_paise: null,
  },
};
function setup() {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <Checkout token="access" close={vi.fn()} />
    </QueryClientProvider>,
  );
}
describe('checkout review (mocked API)', () => {
  beforeEach(() => vi.resetAllMocks());
  it('shows the address bound to the preview before confirmation', async () => {
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/preview')
        return {
          ...preview,
          delivery_address_id: 'addr-1',
          delivery_location_source: 'default_address',
        } as never;
      if (path === '/api/me/addresses')
        return [
          { id: 'addr-1', label: 'Home', address_line_1: 'Example street', city: 'Pune' },
        ] as never;
      throw new Error('unexpected request');
    });
    setup();
    await userEvent.setup().click(screen.getByRole('button', { name: /prepare checkout/i }));
    expect(await screen.findByText(/Deliver to: Home, Example street, Pune/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Confirm order' })).toBeEnabled();
  });
  it('requires a distinct challenge approval before final high-value placement', async () => {
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/preview') return preview as never;
      if (path === '/api/me/addresses') return [] as never;
      if (
        path === '/api/checkout/place' &&
        vi.mocked(request).mock.calls.filter((c) => c[1] === path).length === 1
      )
        throw new ApiClientError('approval', 409, {
          error: {
            code: 'SECOND_APPROVAL_REQUIRED',
            details: { challenge_id: 'challenge', second_confirmation_id: 'second-secret' },
          },
        });
      if (path === '/api/checkout/approvals/challenge')
        return {
          challenge_id: 'challenge',
          restaurant_name: 'Kitchen',
          items: preview.items,
          total_paise: 210000,
          status: 'pending',
          expires_at: preview.confirmation_expires_at,
        } as never;
      if (path.endsWith('/approve')) return {} as never;
      return { order_number: 'TG1' } as never;
    });
    setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /prepare checkout/i }));
    await user.click(await screen.findByRole('button', { name: 'Confirm order' }));
    expect(await screen.findByText('Additional approval')).toBeInTheDocument();
    expect(screen.queryByText('first-secret')).not.toBeInTheDocument();
    expect(
      vi.mocked(request).mock.calls.filter((c) => c[1] === '/api/checkout/place'),
    ).toHaveLength(1);
    await user.click(screen.getByRole('button', { name: 'Approve this amount' }));
    await user.click(await screen.findByRole('button', { name: 'Place approved order' }));
    expect(await screen.findByText(/order TG1 placed/i)).toBeInTheDocument();
  });
  it('surfaces expired confirmations without claiming placement', async () => {
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/preview') return preview as never;
      if (path === '/api/me/addresses') return [] as never;
      throw new ApiClientError('expired', 409, {
        error: { code: 'CONFIRMATION_EXPIRED', message: 'Confirmation expired; preview again.' },
      });
    });
    setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /prepare checkout/i }));
    await user.click(await screen.findByRole('button', { name: 'Confirm order' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Confirmation expired');
    expect(screen.queryByText(/order .* placed/i)).not.toBeInTheDocument();
  });
  it('places a standard order only after explicit confirmation', async () => {
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/preview')
        return { ...preview, requires_additional_approval: false, total_paise: 50000 } as never;
      if (path === '/api/me/addresses') return [] as never;
      return { order_number: 'NORMAL' } as never;
    });
    setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /prepare checkout/i }));
    expect(await screen.findByRole('button', { name: 'Confirm order' })).toBeEnabled();
    expect(vi.mocked(request).mock.calls.some((c) => c[1] === '/api/checkout/place')).toBe(false);
    await user.click(screen.getByRole('button', { name: 'Confirm order' }));
    expect(await screen.findByText(/order NORMAL placed/i)).toBeInTheDocument();
  });
  it('never retries a placement after a network interruption', async () => {
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/preview') return preview as never;
      if (path === '/api/me/addresses') return [] as never;
      throw new TypeError('network');
    });
    setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /prepare checkout/i }));
    await user.click(await screen.findByRole('button', { name: 'Confirm order' }));
    expect(await screen.findByText(/Do not submit again/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Confirm order' })).toBeDisabled();
    expect(
      vi.mocked(request).mock.calls.filter((c) => c[1] === '/api/checkout/place'),
    ).toHaveLength(1);
  });
  it('does not place the order after the challenge is declined', async () => {
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/preview') return preview as never;
      if (path === '/api/me/addresses') return [] as never;
      if (path === '/api/checkout/place')
        throw new ApiClientError('approval', 409, {
          error: {
            code: 'SECOND_APPROVAL_REQUIRED',
            details: { challenge_id: 'challenge', second_confirmation_id: 'second-secret' },
          },
        });
      if (path === '/api/checkout/approvals/challenge')
        return {
          challenge_id: 'challenge',
          restaurant_name: 'Kitchen',
          items: preview.items,
          total_paise: 210000,
          status: 'pending',
          expires_at: preview.confirmation_expires_at,
        } as never;
      return {} as never;
    });
    setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /prepare checkout/i }));
    await user.click(await screen.findByRole('button', { name: 'Confirm order' }));
    await user.click(await screen.findByRole('button', { name: 'Decline' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Approval declined');
    expect(
      vi.mocked(request).mock.calls.filter((c) => c[1] === '/api/checkout/place'),
    ).toHaveLength(1);
  });
  it('uses the authenticated challenge for a Genie second approval', async () => {
    const onDecision = vi.fn();
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/approvals/challenge')
        return {
          challenge_id: 'challenge',
          restaurant_name: 'Kitchen',
          items: preview.items,
          total_paise: 210000,
          status: 'pending',
          expires_at: preview.confirmation_expires_at,
        } as never;
      return {} as never;
    });
    render(
      <QueryClientProvider client={new QueryClient()}>
        <Checkout
          token="access"
          close={vi.fn()}
          conversationChallengeId="challenge"
          onChallengeDecision={onDecision}
        />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Approve this amount' }));
    expect(onDecision).toHaveBeenCalledWith(true);
    expect(
      vi
        .mocked(request)
        .mock.calls.some((c) => c[1] === '/api/checkout/approvals/challenge/approve'),
    ).toBe(true);
    expect(vi.mocked(request).mock.calls.some((c) => c[1] === '/api/checkout/place')).toBe(false);
  });
  it('reconciles a committed order when place response is lost', async () => {
    vi.mocked(request).mockImplementation(async (_token, path) => {
      if (path === '/api/checkout/preview') return preview as never;
      if (path === '/api/me/addresses') return [] as never;
      if (path === '/api/checkout/place') throw new TypeError('Failed to fetch');
      if (path === '/api/checkout/reconcile')
        return {
          status: 'placed',
          order_number: 'TWG-RECONCILED-01',
        } as never;
      return {} as never;
    });
    setup();
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /prepare checkout/i }));
    await user.click(await screen.findByRole('button', { name: 'Confirm order' }));
    expect(await screen.findByRole('status')).toHaveTextContent('TWG-RECONCILED-01');
  });
});
