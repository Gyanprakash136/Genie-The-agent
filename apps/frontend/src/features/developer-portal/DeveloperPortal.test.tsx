import { fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { DeveloperPortal } from './DeveloperPortal';

describe('DeveloperPortal', () => {
  it('shows the MCP quickstart, hosted pending state, and the full tool reference', () => {
    render(<DeveloperPortal />);
    expect(
      screen.getByRole('heading', { name: 'Five-minute connection check' }),
    ).toBeInTheDocument();
    expect(screen.getByText('http://localhost:8000')).toBeInTheDocument();
    for (const tool of [
      'search_restaurants',
      'get_menu',
      'set_order_constraints',
      'add_to_cart',
      'view_cart',
      'update_cart_item',
      'remove_from_cart',
      'preview_order',
      'place_order',
      'track_order',
      'cancel_order',
    ]) {
      expect(screen.getByText(tool, { selector: 'summary code' })).toBeInTheDocument();
    }
  });

  it('filters documentation navigation and keeps the selected section link', async () => {
    render(<DeveloperPortal />);
    const user = userEvent.setup();
    await user.type(screen.getByRole('searchbox', { name: 'Search documentation' }), 'Python');
    expect(screen.getByRole('link', { name: 'Python MCP SDK' })).toHaveAttribute(
      'href',
      '#dev/doc-python',
    );
    expect(screen.queryByRole('link', { name: 'MCP Inspector' })).not.toBeInTheDocument();
  });

  it('changes command endpoint context without claiming hosted availability', async () => {
    render(<DeveloperPortal />);
    const user = userEvent.setup();
    await user.selectOptions(screen.getByLabelText('Environment'), 'hosted');
    expect(screen.getByText(/no verified public MCP endpoint/i)).toBeInTheDocument();
    expect(
      screen.getByText('https://<your-backend-host>/mcp', { selector: '.dp-meta code' }),
    ).toBeInTheDocument();
  });

  it('opens and closes the mobile documentation navigation', async () => {
    render(<DeveloperPortal />);
    const user = userEvent.setup();
    const button = screen.getByRole('button', { name: 'Browse docs' });
    await user.click(button);
    expect(button).toHaveAttribute('aria-expanded', 'true');
    await user.click(
      within(screen.getByRole('dialog', { name: 'Developer documentation' })).getByRole('link', {
        name: 'Quickstart',
      }),
    );
    expect(button).toHaveAttribute('aria-expanded', 'false');
  });

  it('traps keyboard focus and restores it when the drawer closes', async () => {
    render(<DeveloperPortal />);
    const user = userEvent.setup();
    const trigger = screen.getByRole('button', { name: 'Browse docs' });
    await user.click(trigger);
    const close = screen.getByRole('button', { name: 'Close documentation' });
    expect(close).toHaveFocus();
    await user.tab({ shift: true });
    expect(within(screen.getByRole('dialog')).getAllByRole('link').at(-1)).toHaveFocus();
    await user.tab();
    expect(close).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(trigger).toHaveFocus();
    expect(document.body).not.toHaveClass('dp-drawer-open');
  });

  it('copies a command to the clipboard and confirms completion', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    render(<DeveloperPortal />);
    fireEvent.click(screen.getAllByRole('button', { name: 'Copy' })[0]!);
    expect(writeText).toHaveBeenCalledWith('curl -fsS http://localhost:8000/health/ready');
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeInTheDocument();
  });

  it('supports keyboard navigation and opens a deep link on initial load', async () => {
    const scroll = vi.fn();
    const previous = Element.prototype.scrollIntoView;
    Element.prototype.scrollIntoView = scroll;
    window.history.replaceState(null, '', '#dev/doc-python');
    try {
      render(<DeveloperPortal />);
      expect(scroll).toHaveBeenCalledWith({ behavior: 'instant', block: 'start' });
      const user = userEvent.setup();
      const search = screen.getByRole('searchbox');
      search.focus();
      await user.type(search, 'Python');
      await user.tab();
      expect(screen.getByLabelText('Environment')).toHaveFocus();
      await user.tab();
      expect(screen.getByRole('link', { name: 'Python MCP SDK' })).toHaveFocus();
      expect(screen.getByRole('link', { name: 'Python MCP SDK' })).toHaveAttribute(
        'aria-current',
        'location',
      );
    } finally {
      Element.prototype.scrollIntoView = previous;
      window.history.replaceState(null, '', '#dev');
    }
  });

  it('discloses generated input and output schemas when a tool is expanded', async () => {
    render(<DeveloperPortal />);
    const tool = screen
      .getByText('search_restaurants', { selector: 'summary code' })
      .closest('details');
    expect(tool).not.toBeNull();
    await userEvent.setup().click(within(tool as HTMLElement).getByText('search_restaurants'));
    expect(
      within(tool as HTMLElement).getByText('SearchRestaurantsInput · JSON Schema'),
    ).toBeInTheDocument();
    expect(
      within(tool as HTMLElement).getByText('SearchRestaurantsOutput · JSON Schema'),
    ).toBeInTheDocument();
    expect(within(tool as HTMLElement).getByText('quantity')).toBeInTheDocument();
    expect(within(tool as HTMLElement).getByText('sort_by')).toBeInTheDocument();
    await userEvent
      .setup()
      .click(within(tool as HTMLElement).getByText('Exact MCP argument envelope'));
    expect(within(tool as HTMLElement).getByText('params')).toBeInTheDocument();
  });
});
