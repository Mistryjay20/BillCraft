import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { toast } from 'sonner';
import { Lock, Mail, User, Building2, ArrowRight, ShieldCheck } from 'lucide-react';
import { useAuthStore } from '../stores/useAuthStore.js';
import { apiRequest } from '../services/api.js';
import { SHOW_DEMO_CREDENTIALS } from '../config/runtime.js';
import { Button } from '../components/ui/Button.jsx';
import { Field, Input } from '../components/ui/Input.jsx';

export function AuthPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const setSession = useAuthStore((s) => s.setSession);

  const [mode, setMode] = useState(searchParams.get('mode') === 'register' ? 'register' : 'login');
  const [email, setEmail] = useState(SHOW_DEMO_CREDENTIALS ? 'rajesh@shreeenterprises.in' : '');
  const [password, setPassword] = useState(SHOW_DEMO_CREDENTIALS ? 'BillCraft@2026' : '');
  const [fullName, setFullName] = useState('');
  const [organizationName, setOrganizationName] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const endpoint = mode === 'login' ? '/auth/login' : '/auth/register';
      const payload =
        mode === 'login'
          ? { email, password }
          : { email, password, fullName, organizationName };
      const data = await apiRequest(endpoint, { method: 'POST', body: payload });
      setSession(data);
      toast.success(mode === 'login' ? 'Signed in to BillCraft' : 'Organization workspace created');
      const returnTo = searchParams.get('returnTo') || '/';
      navigate(returnTo.startsWith('/') && !returnTo.startsWith('//') ? returnTo : '/');
    } catch (err) {
      toast.error(err.message || 'Authentication failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center p-6">
      <div className="w-full max-w-4xl grid grid-cols-1 lg:grid-cols-12 bg-white border border-slate-200 rounded-2xl overflow-hidden shadow-sm">
        {/* Left Brand Panel */}
        <div className="lg:col-span-5 bg-[#111827] text-white p-8 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-[#2563EB] flex items-center justify-center font-display font-bold text-sm">
                BC
              </div>
              <div>
                <div className="font-display font-bold text-lg leading-none">BillCraft</div>
                <div className="text-xs text-slate-400 mt-1">Design. Generate. Manage.</div>
              </div>
            </div>

            <h2 className="font-display text-2xl font-semibold mt-10 leading-snug text-balance">
              Visual Form Builder & Custom Billing Platform
            </h2>
            <p className="text-sm text-slate-300 mt-3 leading-relaxed">
              Design pixel-accurate GST invoices, quotations, and thermal receipts with drag-and-drop forms, live data bindings, and print-ready PDFs.
            </p>
          </div>

          {SHOW_DEMO_CREDENTIALS ? (
            <div className="mt-10 pt-6 border-t border-slate-800 space-y-2 text-xs text-slate-300">
              <div className="font-semibold text-white">Development Demo Workspace</div>
              <div>Email: <span className="font-mono text-slate-200">rajesh@shreeenterprises.in</span></div>
              <div>Password: <span className="font-mono text-slate-200">BillCraft@2026</span></div>
            </div>
          ) : (
            <div className="mt-10 pt-6 border-t border-slate-800 space-y-2 text-xs text-slate-300">
              <div className="flex items-center gap-2 font-semibold text-white">
                <ShieldCheck className="w-4 h-4 text-emerald-400" />
                <span>Multi-Tenant Encrypted Workspace</span>
              </div>
              <p className="text-slate-400 leading-relaxed">
                Sign in with your organization credentials. All invoices, quotations, and reports are isolated per workspace.
              </p>
            </div>
          )}
        </div>

        {/* Right Auth Form */}
        <div className="lg:col-span-7 p-8 sm:p-10">
          <div className="flex items-center gap-1 p-1 bg-slate-100 rounded-lg w-fit mb-6">
            <button
              type="button"
              onClick={() => setMode('login')}
              className={`px-4 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer ${
                mode === 'login' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => setMode('register')}
              className={`px-4 py-1.5 text-xs font-medium rounded-md transition-colors cursor-pointer ${
                mode === 'register' ? 'bg-white text-[#111827] shadow-xs' : 'text-[#64748B] hover:text-[#111827]'
              }`}
            >
              Create Account
            </button>
          </div>

          <h1 className="font-display text-xl font-semibold text-[#111827]">
            {mode === 'login' ? 'Sign in to your workspace' : 'Register a new organization'}
          </h1>
          <p className="text-sm text-[#64748B] mt-1">
            {mode === 'login'
              ? 'Access invoices, visual templates, customers, and GST reports.'
              : 'Set up multi-tenant billing with INR GST support in seconds.'}
          </p>

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            {mode === 'register' && (
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                <Field label="Full Name" required>
                  <div className="relative">
                    <User className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <Input
                      className="pl-9"
                      required
                      value={fullName}
                      onChange={(e) => setFullName(e.target.value)}
                      placeholder="Full Name"
                    />
                  </div>
                </Field>
                <Field label="Business / Organization Name" required>
                  <div className="relative">
                    <Building2 className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                    <Input
                      className="pl-9"
                      required
                      value={organizationName}
                      onChange={(e) => setOrganizationName(e.target.value)}
                      placeholder="Business Name"
                    />
                  </div>
                </Field>
              </div>
            )}

            <Field label="Work Email" required>
              <div className="relative">
                <Mail className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <Input
                  type="email"
                  autoComplete="email"
                  className="pl-9"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="Email Address"
                />
              </div>
            </Field>

            <Field label="Password" required>
              <div className="relative">
                <Lock className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <Input
                  type="password"
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  minLength={mode === 'register' ? 6 : 1}
                  maxLength={128}
                  className="pl-9"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                />
              </div>
            </Field>

            <div className="pt-2">
              <Button type="submit" disabled={loading} className="w-full justify-center h-10">
                {loading ? 'Authenticating...' : mode === 'login' ? 'Sign In to Workspace' : 'Create Workspace'}
                <ArrowRight className="w-4 h-4" />
              </Button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
}
