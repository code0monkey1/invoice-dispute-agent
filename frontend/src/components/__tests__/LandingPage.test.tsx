import { describe, it, expect, vi, afterEach, beforeAll } from 'vitest';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import LandingPage from '../LandingPage';
import { AuthContext, type AuthContextType } from '../../contexts/auth';

const auth: AuthContextType = {
  user: null,
  isGuest: false,
  loading: false,
  signIn: vi.fn(),
  connectGmail: vi.fn(),
  signOut: vi.fn(),
  enterAsGuest: vi.fn(),
};

function mockReducedMotion(reduce: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn().mockImplementation((query: string) => ({
      matches: reduce && query.includes('prefers-reduced-motion'),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
      onchange: null,
    })),
  );
}

function renderLanding() {
  return render(
    <MemoryRouter>
      <AuthContext.Provider value={auth}>
        <LandingPage />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

// jsdom does not implement element scrolling, which the run's log uses.
beforeAll(() => {
  Element.prototype.scrollTo = vi.fn();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe('LandingPage hero', () => {
  it('shows the agent run exactly once and no separate run section', () => {
    mockReducedMotion(false);
    renderLanding();
    expect(screen.getAllByRole('region', { name: /Example run for INV-042/ })).toHaveLength(1);
    expect(screen.queryByText(/See a full run on one invoice/i)).not.toBeInTheDocument();
  });

  it('puts the run in the hero beside the headline', () => {
    mockReducedMotion(false);
    renderLanding();
    const hero = screen.getByRole('heading', { level: 1 }).closest('section')!;
    expect(within(hero).getByRole('region', { name: /Example run for INV-042/ })).toBeInTheDocument();
  });

  it('shows every step at once under reduced motion', () => {
    mockReducedMotion(true);
    renderLanding();
    expect(screen.getByText('Step 13 of 13')).toBeInTheDocument();
  });

  it('keeps the live regions quiet while auto-playing', () => {
    mockReducedMotion(false);
    renderLanding();
    expect(screen.getByText('Step 1 of 13')).toHaveAttribute('aria-live', 'off');
    expect(screen.getByText(/I drop in the PDF/)).toHaveAttribute('aria-live', 'off');
  });

  it('announces steps politely once the visitor takes control', async () => {
    mockReducedMotion(false);
    renderLanding();
    await userEvent.click(screen.getByRole('button', { name: 'Pause the example' }));
    expect(screen.getByText('Step 1 of 13')).toHaveAttribute('aria-live', 'polite');
    expect(screen.getByText(/I drop in the PDF/)).toHaveAttribute('aria-live', 'polite');
  });

  it('says the same thing as the example: the agent suggests, the visitor approves', () => {
    mockReducedMotion(false);
    renderLanding();
    expect(screen.getByText(/suggests when to get firmer\. You approve every email/)).toBeInTheDocument();
    expect(screen.queryByText(/Your only step/)).not.toBeInTheDocument();
  });

  it('holds the example still while the pointer is over the steps', () => {
    vi.useFakeTimers();
    mockReducedMotion(false);
    renderLanding();
    const log = screen.getByRole('list', { name: 'Steps so far' });
    fireEvent.pointerEnter(log, { pointerType: 'mouse' });
    act(() => { vi.advanceTimersByTime(10_000); });
    expect(screen.getByText('Step 1 of 13')).toBeInTheDocument();
    fireEvent.pointerLeave(log, { pointerType: 'mouse' });
    act(() => { vi.advanceTimersByTime(1_500); });
    expect(screen.getByText('Step 2 of 13')).toBeInTheDocument();
  });

  it('carries on after Approve is clicked, even with the pointer still there', () => {
    vi.useFakeTimers();
    mockReducedMotion(false);
    renderLanding();
    for (let i = 0; i < 4; i++) act(() => { vi.advanceTimersByTime(1_500); });
    fireEvent.pointerEnter(screen.getByRole('list', { name: 'Steps so far' }), { pointerType: 'mouse' });
    fireEvent.click(screen.getByRole('button', { name: 'Approve and send' }));
    expect(screen.getByText('Step 6 of 13')).toBeInTheDocument();
    act(() => { vi.advanceTimersByTime(1_500); });
    expect(screen.getByText('Step 7 of 13')).toBeInTheDocument();
  });

  it('ends on the outcome, not on "Agent working"', () => {
    mockReducedMotion(true);
    renderLanding();
    expect(screen.getByText('Payment promised')).toBeInTheDocument();
    expect(screen.queryByText('Agent working')).not.toBeInTheDocument();
  });
});

describe('LandingPage claims', () => {
  it('shows the three customer quotes word for word, without photos', () => {
    mockReducedMotion(true);
    renderLanding();
    const section = screen.getByRole('region', { name: 'Loved by people who hate chasing' });
    const quotes = within(section).getAllByRole('figure').map((figure) => figure.textContent);
    expect(quotes).toEqual([
      '“A client owed us £8,400 for 90 days. InvoiceChaser drafted a formal demand. They paid two days after the demand went out.”Daniel OkaforCo-founder, two-person studio, London, UK',
      '“Now the agent writes [the reminder], I tweak a word or two, and hit approve. Three of my late clients paid within a week.”Maya ChenBrand designer, freelance, Portland, OR',
      "“Every reminder is from my own Gmail, in my own thread. I just don't have to be the one writing the awkward part anymore.”Priya RamanIndependent consultant, Singapore",
    ]);
    expect(section.querySelector('img')).toBeNull();
  });

  it('shows no false download message', () => {
    mockReducedMotion(true);
    renderLanding();
    expect(screen.queryByText(/^Downloaded/)).not.toBeInTheDocument();
  });
});
