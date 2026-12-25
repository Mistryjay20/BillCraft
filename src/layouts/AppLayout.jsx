import { useState, useEffect, useRef } from 'react';
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  LayoutDashboard,
  FileText,
  FileSpreadsheet,
  Layers,
  Users,
  Package,
  Database,
  History,
  BarChart3,
  UserCog,
  Settings,
  Search,
  Bell,
  Building2,
  ChevronDown,
  LogOut,
  Plus,
  Share2,
  Menu,
  X,
} from 'lucide-react';
import { useAuthStore } from '../stores/useAuthStore.js';
import { apiRequest } from '../services/api.js';
import { cn } from '../utils/cn.js';
import { formatDate } from '../utils/formatters.js';

const NAV_ITEMS = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/invoices', label: 'Invoices', icon: FileText },
  { to: '/quotations', label: 'Quotations', icon: FileSpreadsheet },
  { to: '/templates', label: 'Templates', icon: Layers },
  {
    label: 'Master Data',
    icon: Database,
    children: [
      { to: '/customers', label: 'Customers', icon: Users },
      { to: '/products', label: 'Products', icon: Package },
    ],
  },
  { to: '/history', label: 'Bill History', icon: History },
  { to: '/sharing', label: 'Sharing History', icon: Share2 },
  { to: '/reports', label: 'Reports', icon: BarChart3 },
  { to: '/users', label: 'User Management', icon: UserCog },
  { to: '/settings', label: 'Settings', icon: Settings },
];

const ROUTE_TITLES = {
  '/': 'Dashboard',
  '/invoices': 'Invoices',
  '/invoices/new': 'Create Invoice',
  '/quotations': 'Quotations',
  '/quotations/new': 'Create Quotation',
  '/templates': 'Templates',
  '/customers': 'Customers',
  '/products': 'Products',
  '/history': 'Unified Document History',
  '/sharing': 'Sharing History',
  '/reports': 'Reports & Business Intelligence',
  '/users': 'User Management',
  '/settings': 'Organization Settings',
};

export function AppLayout() {
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user, organizations, activeOrgId, setActiveOrgId, logout } = useAuthStore();

  const [searchQuery, setSearchQuery] = useState('');
  const [searchOpen, setSearchOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [orgMenuOpen, setOrgMenuOpen] = useState(false);
  const [profileMenuOpen, setProfileMenuOpen] = useState(false);
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [masterDataOpen, setMasterDataOpen] = useState(
    location.pathname.startsWith('/customers') || location.pathname.startsWith('/products')
  );
  const searchRef = useRef(null);

  const activeOrg = organizations.find((o) => o.id === activeOrgId) || organizations[0];

  const pageTitle = (() => {
    if (location.pathname.includes('/design')) return 'Visual Form & Document Designer';
    if (location.pathname.startsWith('/invoices/') && location.pathname !== '/invoices/new') return 'Invoice Details';
    if (location.pathname.startsWith('/quotations/') && location.pathname !== '/quotations/new') return 'Quotation Details';
    return ROUTE_TITLES[location.pathname] || 'BillCraft';
  })();

  const { data: searchData } = useQuery({
    queryKey: ['global-search', activeOrgId, searchQuery],
    queryFn: () => apiRequest(`/search?q=${encodeURIComponent(searchQuery)}`),
    enabled: Boolean(searchQuery.trim().length >= 2 && activeOrgId),
  });

  const { data: dashNotifs } = useQuery({
    queryKey: ['notifications-feed', activeOrgId],
    queryFn: () => apiRequest('/reports/dashboard'),
    enabled: Boolean(activeOrgId),
  });

  useEffect(() => {
    const handler = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        searchRef.current?.focus();
      }
      if (e.key === 'Escape') {
        setSearchOpen(false);
        setNotifOpen(false);
        setOrgMenuOpen(false);
        setProfileMenuOpen(false);
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, []);

  useEffect(() => {
    if (location.pathname.startsWith('/customers') || location.pathname.startsWith('/products')) {
      setMasterDataOpen(true);
    }
  }, [location.pathname]);

  const handleOrgSwitch = (orgId) => {
    setActiveOrgId(orgId);
    setOrgMenuOpen(false);
    queryClient.invalidateQueries();
  };

  const handleLogout = async () => {
    const rt = useAuthStore.getState().refreshToken;
    try {
      await apiRequest('/auth/logout', { method: 'POST', body: { refreshToken: rt } });
    } catch {
      // ignore
    }
    logout();
    navigate('/login');
  };

  return (
    <div className="min-h-screen flex bg-[#F8FAFC] text-[#111827]">
      {/* Persistent Dark Sidebar (#111827) */}
      {mobileNavOpen && (
        <button
          type="button"
          aria-label="Close navigation menu"
          onClick={() => setMobileNavOpen(false)}
          className="fixed inset-0 z-40 bg-black/40 lg:hidden no-print"
        />
      )}
      <aside className={cn(
        'fixed inset-y-0 left-0 z-50 w-60 bg-[#111827] text-slate-300 flex flex-col shrink-0 border-r border-slate-800 no-print transition-transform lg:static lg:z-auto lg:translate-x-0',
        mobileNavOpen ? 'translate-x-0' : '-translate-x-full'
      )}>
        <div className="h-16 px-5 flex items-center gap-3 border-b border-slate-800/80">
          <div className="w-8 h-8 rounded-lg bg-[#2563EB] flex items-center justify-center text-white font-display font-bold text-sm shrink-0">
            BC
          </div>
          <div className="min-w-0">
            <div className="font-display font-bold text-white text-base tracking-tight leading-none">BillCraft</div>
            <div className="text-[11px] text-slate-400 mt-1 truncate">Design. Generate. Manage.</div>
          </div>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-0.5 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            if (item.children) {
              const activeChild = item.children.some((child) => location.pathname.startsWith(child.to));
              return (
                <div key={item.label}>
                  <button
                    type="button"
                    aria-expanded={masterDataOpen}
                    aria-controls="master-data-navigation"
                    onClick={() => setMasterDataOpen((open) => !open)}
                    className={cn(
                      'w-full flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                      activeChild ? 'text-white' : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                    )}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span className="truncate flex-1 text-left">{item.label}</span>
                    <ChevronDown className={cn('w-3.5 h-3.5 transition-transform', masterDataOpen && 'rotate-180')} />
                  </button>
                  {masterDataOpen && (
                    <div id="master-data-navigation" className="ml-4 pl-3 border-l border-slate-700 space-y-0.5 mt-0.5">
                      {item.children.map((child) => {
                        const ChildIcon = child.icon;
                        return (
                          <NavLink
                            key={child.to}
                            to={child.to}
                            onClick={() => setMobileNavOpen(false)}
                            className={({ isActive }) => cn(
                              'flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                              isActive ? 'bg-[#2563EB] text-white' : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                            )}
                          >
                            <ChildIcon className="w-4 h-4 shrink-0" />
                            <span className="truncate">{child.label}</span>
                          </NavLink>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            }
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                onClick={() => setMobileNavOpen(false)}
                className={({ isActive }) =>
                  cn(
                    'flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                    isActive
                      ? 'bg-[#2563EB] text-white'
                      : 'text-slate-300 hover:bg-slate-800/70 hover:text-white'
                  )
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </NavLink>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800/80">
          <button
            type="button"
            onClick={() => navigate('/invoices/new')}
            className="w-full h-9 px-3 bg-slate-800 hover:bg-slate-700 text-white text-xs font-medium rounded-lg flex items-center justify-center gap-2 transition-colors cursor-pointer"
          >
            <Plus className="w-3.5 h-3.5" />
            New Invoice
          </button>
        </div>
      </aside>

      {/* Main Workspace */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar */}
        <header className="h-16 bg-white border-b border-slate-200 px-6 flex items-center justify-between gap-6 shrink-0 no-print">
          {/* Zone 1: Page Title */}
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              aria-label={mobileNavOpen ? 'Close navigation menu' : 'Open navigation menu'}
              aria-expanded={mobileNavOpen}
              onClick={() => setMobileNavOpen((open) => !open)}
              className="lg:hidden h-9 w-9 shrink-0 rounded-lg border border-slate-200 flex items-center justify-center text-slate-600 hover:bg-slate-50"
            >
              {mobileNavOpen ? <X className="w-4 h-4" /> : <Menu className="w-4 h-4" />}
            </button>
            <h1 className="font-display text-lg font-semibold text-[#111827] truncate">{pageTitle}</h1>
          </div>

          {/* Zone 2: Global Search */}
          <div className="relative flex-1 max-w-md">
            <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              ref={searchRef}
              type="text"
              value={searchQuery}
              onFocus={() => setSearchOpen(true)}
              onChange={(e) => {
                setSearchQuery(e.target.value);
                setSearchOpen(true);
              }}
              placeholder="Search invoices, customers, products, templates..."
              className="w-full h-9 pl-9 pr-12 text-sm bg-slate-50 border border-slate-200 rounded-lg focus:outline-none focus:bg-white focus:border-[#2563EB] transition-colors"
            />
            <span className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[11px] font-mono text-slate-400">
              Ctrl+K
            </span>

            {searchOpen && searchQuery.trim().length >= 2 && (
              <div className="absolute left-0 right-0 top-11 bg-white border border-slate-200 rounded-xl shadow-lg z-40 overflow-hidden">
                {searchData?.results?.length ? (
                  <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto">
                    {searchData.results.map((r) => (
                      <button
                        key={`${r.type}-${r.id}`}
                        type="button"
                        onClick={() => {
                          setSearchOpen(false);
                          setSearchQuery('');
                          navigate(r.path);
                        }}
                        className="w-full px-4 py-2.5 text-left hover:bg-slate-50 flex items-center justify-between gap-3 cursor-pointer"
                      >
                        <div className="min-w-0">
                          <div className="text-sm font-medium text-[#111827] truncate">{r.title}</div>
                          <div className="text-xs text-[#64748B] truncate">{r.subtitle}</div>
                        </div>
                        <span className="text-[11px] text-[#64748B] capitalize shrink-0">{r.type}</span>
                      </button>
                    ))}
                  </div>
                ) : (
                  <div className="px-4 py-4 text-xs text-[#64748B]">No matching records found.</div>
                )}
              </div>
            )}
          </div>

          {/* Zone 3: Organization Selector, Notifications, User Profile */}
          <div className="flex items-center gap-3 shrink-0">
            {/* Organization Selector */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setOrgMenuOpen((v) => !v);
                  setNotifOpen(false);
                  setProfileMenuOpen(false);
                }}
                className="h-9 px-3 border border-slate-200 rounded-lg bg-white hover:bg-slate-50 text-sm font-medium text-[#111827] flex items-center gap-2 cursor-pointer"
              >
                <Building2 className="w-4 h-4 text-[#2563EB] shrink-0" />
                <span className="max-w-[150px] truncate">{activeOrg?.name || 'Select Org'}</span>
                <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
              </button>

              {orgMenuOpen && (
                <div className="absolute right-0 top-11 w-64 bg-white border border-slate-200 rounded-xl shadow-lg z-40 py-1.5">
                  <div className="px-3 py-1.5 text-[11px] font-medium text-[#64748B]">Organizations</div>
                  {organizations.map((org) => (
                    <button
                      key={org.id}
                      type="button"
                      onClick={() => handleOrgSwitch(org.id)}
                      className={cn(
                        'w-full px-3 py-2 text-left text-sm flex items-center justify-between hover:bg-slate-50 cursor-pointer',
                        org.id === activeOrgId && 'bg-[#EFF6FF] text-[#2563EB] font-medium'
                      )}
                    >
                      <span className="truncate">{org.name}</span>
                      <span className="text-xs text-[#64748B] shrink-0">{org.role}</span>
                    </button>
                  ))}
                  <div className="border-t border-slate-100 mt-1 pt-1 px-2">
                    <button
                      type="button"
                      onClick={() => {
                        setOrgMenuOpen(false);
                        navigate('/settings');
                      }}
                      className="w-full px-2 py-1.5 text-left text-xs font-medium text-[#2563EB] hover:bg-slate-50 rounded-md flex items-center gap-1.5 cursor-pointer"
                    >
                      <Plus className="w-3.5 h-3.5" />
                      Manage Organizations
                    </button>
                  </div>
                </div>
              )}
            </div>

            {/* Notifications */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setNotifOpen((v) => !v);
                  setOrgMenuOpen(false);
                  setProfileMenuOpen(false);
                }}
                className="h-9 w-9 border border-slate-200 rounded-lg bg-white hover:bg-slate-50 flex items-center justify-center text-slate-600 relative cursor-pointer"
                aria-label="Activity notifications"
              >
                <Bell className="w-4 h-4" />
              </button>

              {notifOpen && (
                <div className="absolute right-0 top-11 w-80 bg-white border border-slate-200 rounded-xl shadow-lg z-40 overflow-hidden">
                  <div className="px-4 py-2.5 border-b border-slate-100 flex items-center justify-between">
                    <span className="text-xs font-semibold text-[#111827]">Recent Workspace Activity</span>
                    <span className="text-[11px] text-[#64748B]">{activeOrg?.name}</span>
                  </div>
                  <div className="divide-y divide-slate-100 max-h-72 overflow-y-auto">
                    {(dashNotifs?.recentActivities || []).map((act) => (
                      <div key={act.id} className="px-4 py-2.5 text-xs">
                        <div className="font-medium text-[#111827]">
                          {act.metadata?.summary || act.action}
                        </div>
                        <div className="text-[#64748B] mt-0.5">
                          {act.userName || 'System'} · {formatDate(act.createdAt, 'dd MMM, HH:mm')}
                        </div>
                      </div>
                    ))}
                    {!(dashNotifs?.recentActivities || []).length && (
                      <div className="px-4 py-6 text-center text-xs text-[#64748B]">No recent activity yet.</div>
                    )}
                  </div>
                </div>
              )}
            </div>

            {/* User Profile */}
            <div className="relative">
              <button
                type="button"
                onClick={() => {
                  setProfileMenuOpen((v) => !v);
                  setOrgMenuOpen(false);
                  setNotifOpen(false);
                }}
                className="flex items-center gap-2.5 pl-1.5 pr-2.5 py-1 rounded-lg hover:bg-slate-100 transition-colors cursor-pointer"
              >
                {user?.avatarUrl ? (
                  <img
                    src={user.avatarUrl}
                    alt={user.fullName}
                    referrerPolicy="no-referrer"
                    className="w-8 h-8 rounded-full object-cover border border-slate-200"
                  />
                ) : (
                  <div className="w-8 h-8 rounded-full bg-slate-200 text-slate-700 text-xs font-semibold flex items-center justify-center">
                    {(user?.fullName || 'U').slice(0, 2).toUpperCase()}
                  </div>
                )}
                <div className="text-left hidden sm:block">
                  <div className="text-xs font-semibold text-[#111827] leading-tight">{user?.fullName || 'User'}</div>
                  <div className="text-[11px] text-[#64748B] leading-tight">{activeOrg?.role || 'Member'}</div>
                </div>
              </button>

              {profileMenuOpen && (
                <div className="absolute right-0 top-11 w-56 bg-white border border-slate-200 rounded-xl shadow-lg z-40 py-1.5">
                  <div className="px-3.5 py-2 border-b border-slate-100">
                    <div className="text-xs font-semibold text-[#111827] truncate">{user?.fullName}</div>
                    <div className="text-[11px] text-[#64748B] truncate">{user?.email}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => {
                      setProfileMenuOpen(false);
                      navigate('/settings');
                    }}
                    className="w-full px-3.5 py-2 text-left text-xs text-[#111827] hover:bg-slate-50 cursor-pointer"
                  >
                    Business Profile & Settings
                  </button>
                  <button
                    type="button"
                    onClick={handleLogout}
                    className="w-full px-3.5 py-2 text-left text-xs text-[#DC2626] hover:bg-red-50 flex items-center gap-2 cursor-pointer"
                  >
                    <LogOut className="w-3.5 h-3.5" />
                    Sign Out
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {/* Main Content Viewport */}
        <main className="flex-1 p-6 overflow-y-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
