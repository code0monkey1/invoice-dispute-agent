import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen } from '@testing-library/react';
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

function renderLanding(overrides: Partial<AuthContextType> = {}) {
  return render(
    <MemoryRouter>
      <AuthContext.Provider value={{ ...auth, ...overrides }}>
        <LandingPage />
      </AuthContext.Provider>
    </MemoryRouter>,
  );
}

afterEach(() => {
  vi.clearAllMocks();
});

describe('LandingPage', () => {
  it('renders the hero headline and interactive 4-step walkthrough', async () => {
    renderLanding();
    expect(screen.getByText(/Stop chasing\./)).toBeInTheDocument();
    expect(screen.getByText(/Start recovering\./)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Jump to step 1: Upload invoice/i })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Jump to step 2: Approve mail/i })).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /Jump to step 2: Approve mail/i }));
    expect(screen.getByText(/The AI is drafting the email on screen/i)).toBeInTheDocument();
  });

  it('switches the Pick Your Chase scenario cards', async () => {
    renderLanding();
    expect(screen.getByText(/Best for invoices 30-60 days late/i)).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /Last chance/i }));
    expect(screen.getByText(/Best for invoices 60\+ days late/i)).toBeInTheDocument();
  });

  it('opens the guest demo modal and starts a guest session', async () => {
    const enterAsGuest = vi.fn();
    renderLanding({ enterAsGuest });

    await userEvent.click(screen.getAllByRole('button', { name: /Try live demo/i })[0]);
    const dialog = screen.getByRole('dialog', { name: 'Try the demo' });
    expect(dialog).toBeInTheDocument();

    await userEvent.type(screen.getByRole('textbox', { name: 'Your name' }), 'Maya');
    await userEvent.click(screen.getByRole('button', { name: 'Start the demo' }));
    expect(enterAsGuest).toHaveBeenCalledWith('Maya');
  });

  it('shows an error toast when Google sign-in fails', async () => {
    const signIn = vi.fn().mockRejectedValue(new Error('OAuth down'));
    renderLanding({ signIn });

    await userEvent.click(screen.getAllByRole('button', { name: /Connect Gmail/i })[0]);
    expect(await screen.findByRole('alert')).toHaveTextContent(/Google sign-in isn't available/i);
  });
});
