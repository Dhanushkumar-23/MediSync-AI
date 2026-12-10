import { describe, expect, it } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AuthProvider } from '@/context/AuthContext';
import { ToastProvider } from '@/components/ToastContext';
import { LoginPage } from '@/pages/LoginPage';
import { IndiaNetworkMap } from '@/components/IndiaNetworkMap';
import { ConfirmDialog, Pagination, RiskBadge, StatusBadge } from '@/components/ui';

describe('MediSync AI Frontend Components', () => {
  it('renders LoginPage and fills demo credentials on click', () => {
    const qc = new QueryClient();
    render(
      <QueryClientProvider client={qc}>
        <ToastProvider>
          <AuthProvider>
            <MemoryRouter>
              <LoginPage />
            </MemoryRouter>
          </AuthProvider>
        </ToastProvider>
      </QueryClientProvider>
    );

    expect(screen.getByText(/Sign in to MediSync AI/i)).toBeInTheDocument();
    const superAdminBtn = screen.getByText(/Super Administrator/i).closest('button')!;
    fireEvent.click(superAdminBtn);
    const usernameInput = screen.getByPlaceholderText(/e\.g\. superadmin/i) as HTMLInputElement;
    expect(usernameInput.value).toBe('superadmin');
  });

  it('renders RiskBadge and StatusBadge labels properly', () => {
    render(
      <div>
        <RiskBadge risk="critical" />
        <StatusBadge status="pending_approval" />
        <StatusBadge status="cancelled" />
      </div>
    );
    expect(screen.getByText('critical')).toBeInTheDocument();
    expect(screen.getByText('pending approval')).toBeInTheDocument();
    expect(screen.getByText('cancelled')).toBeInTheDocument();
  });

  it('renders ConfirmDialog and Pagination interactively', () => {
    let confirmed = false;
    let nextPage = 1;
    render(
      <div>
        <ConfirmDialog
          open={true}
          onClose={() => {}}
          onConfirm={() => {
            confirmed = true;
          }}
          title="Confirm Action"
          message="Proceed with test?"
          confirmLabel="Yes"
        />
        <Pagination page={1} pageSize={10} total={25} onPageChange={(p) => { nextPage = p; }} />
      </div>
    );
    fireEvent.click(screen.getByText('Yes'));
    expect(confirmed).toBe(true);
    fireEvent.click(screen.getByText('Next'));
    expect(nextPage).toBe(2);
  });

  it('renders IndiaNetworkMap with simulated facility nodes', () => {
    render(
      <IndiaNetworkMap
        facilities={[
          {
            id: 1,
            code: 'FAC-A',
            name: 'Facility A — Pune',
            facility_type: 'Government hospital',
            address: 'Sassoon Rd',
            city: 'Pune',
            state: 'Maharashtra',
            latitude: 18.5204,
            longitude: 73.8567,
            contact_person: 'Dr. Rao',
            contact_phone: '+91-20-1234',
            contact_email: 'a@medisync.demo',
            storage_capacity: 15000,
            cold_storage_capacity: 2000,
            operating_status: 'active',
            is_active: true,
            created_at: '',
            updated_at: '',
            stats: {
              total_units: 5,
              usable_units: 5,
              reserved_units: 0,
              active_batches: 1,
              near_expiry_batches: 0,
              critical_stockouts: 1,
              high_stockouts: 0,
              surplus_medicines: 0,
              utilization_pct: 0.1,
            },
          },
        ]}
      />
    );
    expect(screen.getByText(/FAC-A · Pune/i)).toBeInTheDocument();
  });
});
