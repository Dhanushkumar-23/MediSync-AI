import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom';
import { AuthProvider, useAuth } from '@/context/AuthContext';
import { ToastProvider } from '@/components/ToastContext';
import { AppLayout } from '@/layouts/AppLayout';
import { LoadingState } from '@/components/ui';
import { LoginPage } from '@/pages/LoginPage';
import { DashboardPage } from '@/pages/DashboardPage';
import { FacilitiesPage } from '@/pages/FacilitiesPage';
import { FacilityDetailPage } from '@/pages/FacilityDetailPage';
import { MedicinesPage } from '@/pages/MedicinesPage';
import { InventoryPage } from '@/pages/InventoryPage';
import { BatchDetailPage } from '@/pages/BatchDetailPage';
import { PredictionsPage } from '@/pages/PredictionsPage';
import { ExpiryPage } from '@/pages/ExpiryPage';
import { RedistributionPage } from '@/pages/RedistributionPage';
import { ProcurementPage } from '@/pages/ProcurementPage';
import { TransfersPage } from '@/pages/TransfersPage';
import { TransferDetailPage } from '@/pages/TransferDetailPage';
import { AssistantPage } from '@/pages/AssistantPage';
import { ReportsPage } from '@/pages/ReportsPage';
import { UsersPage } from '@/pages/UsersPage';
import { SettingsPage } from '@/pages/SettingsPage';
import { RoleName } from '@/types';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      staleTime: 15000,
    },
  },
});

const ProtectedRoute: React.FC<{ children: React.ReactNode; roles?: RoleName[] }> = ({ children, roles }) => {
  const { user, loading } = useAuth();
  if (loading) return <LoadingState message="Verifying session..." />;
  if (!user) return <Navigate to="/login" replace />;
  if (roles && !roles.includes(user.role.name)) return <Navigate to="/" replace />;
  return <>{children}</>;
};

export const AppRoutes: React.FC = () => (
  <Routes>
    <Route path="/login" element={<LoginPage />} />
    <Route
      element={
        <ProtectedRoute>
          <AppLayout />
        </ProtectedRoute>
      }
    >
      <Route path="/" element={<DashboardPage />} />
      <Route path="/facilities" element={<FacilitiesPage />} />
      <Route path="/facilities/:id" element={<FacilityDetailPage />} />
      <Route path="/medicines" element={<MedicinesPage />} />
      <Route path="/inventory" element={<InventoryPage />} />
      <Route path="/inventory/batches/:id" element={<BatchDetailPage />} />
      <Route path="/predictions" element={<PredictionsPage />} />
      <Route path="/expiry" element={<ExpiryPage />} />
      <Route path="/redistribution" element={<RedistributionPage />} />
      <Route path="/procurement" element={<ProcurementPage />} />
      <Route path="/transfers" element={<TransfersPage />} />
      <Route path="/transfers/:id" element={<TransferDetailPage />} />
      <Route path="/assistant" element={<AssistantPage />} />
      <Route path="/reports" element={<ReportsPage />} />
      <Route
        path="/users"
        element={
          <ProtectedRoute roles={['super_admin', 'facility_admin']}>
            <UsersPage />
          </ProtectedRoute>
        }
      />
      <Route path="/settings" element={<SettingsPage />} />
    </Route>
    <Route path="*" element={<Navigate to="/" replace />} />
  </Routes>
);

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        <AuthProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </AuthProvider>
      </ToastProvider>
    </QueryClientProvider>
  );
}

export default App;
