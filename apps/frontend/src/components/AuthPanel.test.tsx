import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { AuthPanel } from './AuthPanel';
import { resolveUnverifiedAllergen } from '../services/authApi';

vi.mock('../hooks/useSupabaseAuth', () => ({
  useSupabaseAuth: () => ({
    configured: true,
    loading: false,
    session: { access_token: 'test', user: { id: 'user', email: 'customer@example.test' } },
    client: {},
  }),
}));
vi.mock('../services/authApi', () => ({
  fetchMe: vi.fn().mockResolvedValue({
    profile_completed: true,
    profile: {
      diet: 'veg',
      city: 'Pune',
      restricted_allergens: [],
      unverified_allergens: ['sesame'],
      default_budget_paise: null,
      version: 1,
    },
  }),
  updateMyProfile: vi.fn(),
  resolveUnverifiedAllergen: vi.fn().mockResolvedValue({}),
}));

describe('unsupported allergen resolution', () => {
  it('requires a specific acknowledgement before sending the resolution request', async () => {
    render(
      <QueryClientProvider
        client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
      >
        <AuthPanel />
      </QueryClientProvider>,
    );
    const user = userEvent.setup();
    await user.click(await screen.findByRole('button', { name: 'Review restriction' }));
    const remove = screen.getByRole('button', { name: 'Remove sesame restriction' });
    expect(remove).toBeDisabled();
    expect(resolveUnverifiedAllergen).not.toHaveBeenCalled();
    await user.click(screen.getByRole('checkbox', { name: /no longer need to avoid sesame/i }));
    await user.click(remove);
    expect(resolveUnverifiedAllergen).toHaveBeenCalledWith('test', 'sesame');
  });
});
