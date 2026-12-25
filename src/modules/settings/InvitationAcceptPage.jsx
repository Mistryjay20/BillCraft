import { useEffect, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { Button } from '../../components/ui/Button.jsx';
import { Card } from '../../components/ui/Card.jsx';

export function InvitationAcceptPage() {
  const location = useLocation();
  const token = new URLSearchParams(location.hash.slice(1)).get('invite') || '';
  const navigate = useNavigate();
  const accessToken = useAuthStore((s) => s.accessToken);
  const setOrganizations = useAuthStore((s) => s.setOrganizations);
  const setActiveOrgId = useAuthStore((s) => s.setActiveOrgId);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!accessToken || !token || loading) return;
    let alive = true;
    setLoading(true);
    apiRequest('/organizations/invitations/accept', { method: 'POST', body: { token } })
      .then(async (result) => {
        const data = await apiRequest('/organizations');
        if (!alive) return;
        setOrganizations(data.items || data);
        setActiveOrgId(result.organizationId);
        toast.success(result.status === 'already_member' ? 'You already belong to this organization.' : 'Organization invitation accepted.');
        navigate('/users', { replace: true });
      })
      .catch((err) => { if (alive) setError(err.message || 'This invitation could not be accepted.'); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [accessToken, token]);

  const returnTo = `/invite#invite=${encodeURIComponent(token)}`;
  return (
    <div className="min-h-screen bg-[#F8FAFC] flex items-center justify-center p-6">
      <Card className="w-full max-w-lg p-7 space-y-4">
        <h1 className="font-display text-xl font-semibold text-[#111827]">Organization invitation</h1>
        {!accessToken ? (
          <>
            <p className="text-sm text-[#64748B]">Register with the invited email address, or sign in to accept this invitation.</p>
            <div className="flex gap-2">
              <Button onClick={() => navigate(`/login?mode=register&returnTo=${encodeURIComponent(returnTo)}`)}>Create account</Button>
              <Button variant="secondary" onClick={() => navigate(`/login?returnTo=${encodeURIComponent(returnTo)}`)}>Sign in</Button>
            </div>
          </>
        ) : loading ? (
          <p className="text-sm text-[#64748B]">Checking invitation…</p>
        ) : (
          <>
            <p role="alert" className="text-sm text-rose-700">{error || 'Invitation could not be accepted.'}</p>
            <Button variant="secondary" onClick={() => { setError(''); setLoading(false); window.location.reload(); }}>Try again</Button>
          </>
        )}
      </Card>
    </div>
  );
}
