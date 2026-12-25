import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'sonner';
import { ErrorBoundary } from './components/ErrorBoundary.jsx';
import { useAuthStore } from './stores/useAuthStore.js';
import { AppLayout } from './layouts/AppLayout.jsx';
import { AuthPage } from './pages/AuthPage.jsx';
import { DashboardPage } from './modules/dashboard/DashboardPage.jsx';
import { TemplatesPage } from './modules/templates/TemplatesPage.jsx';
import { TemplateDesignerPage } from './modules/document-designer/TemplateDesignerPage.jsx';
import { CustomersPage } from './modules/customers/CustomersPage.jsx';
import { ProductsPage } from './modules/products/ProductsPage.jsx';
import { InvoicesPage } from './modules/invoices/InvoicesPage.jsx';
import { CreateInvoicePage } from './modules/invoices/CreateInvoicePage.jsx';
import { InvoiceDetailPage } from './modules/invoices/InvoiceDetailPage.jsx';
import { QuotationsPage } from './modules/quotations/QuotationsPage.jsx';
import { CreateQuotationPage } from './modules/quotations/CreateQuotationPage.jsx';
import { QuotationDetailPage } from './modules/quotations/QuotationDetailPage.jsx';
import { PublicQuotationPage } from './modules/quotations/PublicQuotationPage.jsx';
import { BillHistoryPage } from './modules/history/BillHistoryPage.jsx';
import { SharingHistoryPage } from './modules/history/SharingHistoryPage.jsx';
import { ReportsPage } from './modules/reports/ReportsPage.jsx';
import { UsersPage } from './modules/settings/UsersPage.jsx';
import { SettingsPage } from './modules/settings/SettingsPage.jsx';
import { InvitationAcceptPage } from './modules/settings/InvitationAcceptPage.jsx';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function ProtectedRoutes() {
  const accessToken = useAuthStore((s) => s.accessToken);
  if (!accessToken) {
    return <Navigate to="/login" replace />;
  }
  return <AppLayout />;
}

export default function App() {
  return (
    <ErrorBoundary>
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <Routes>
            <Route path="/login" element={<AuthPage />} />
            <Route path="/share/quotations/:token" element={<PublicQuotationPage />} />
            <Route path="/invite" element={<InvitationAcceptPage />} />
            <Route element={<ProtectedRoutes />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/invoices" element={<InvoicesPage />} />
              <Route path="/invoices/new" element={<CreateInvoicePage />} />
              <Route path="/invoices/:id/edit" element={<CreateInvoicePage />} />
              <Route path="/invoices/:id" element={<InvoiceDetailPage />} />
              <Route path="/quotations" element={<QuotationsPage />} />
              <Route path="/quotations/new" element={<CreateQuotationPage />} />
              <Route path="/quotations/:id/edit" element={<CreateQuotationPage />} />
              <Route path="/quotations/:id" element={<QuotationDetailPage />} />
              <Route path="/templates" element={<TemplatesPage />} />
              <Route path="/templates/:id/design" element={<TemplateDesignerPage />} />
              <Route path="/customers" element={<CustomersPage />} />
              <Route path="/products" element={<ProductsPage />} />
              <Route path="/history" element={<BillHistoryPage />} />
              <Route path="/sharing" element={<SharingHistoryPage />} />
              <Route path="/reports" element={<ReportsPage />} />
              <Route path="/users" element={<UsersPage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </BrowserRouter>
        <Toaster position="top-right" richColors />
      </QueryClientProvider>
    </ErrorBoundary>
  );
}
