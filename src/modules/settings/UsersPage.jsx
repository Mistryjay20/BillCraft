import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';
import { UserPlus, Shield, Copy, X } from 'lucide-react';
import { apiRequest } from '../../services/api.js';
import { useAuthStore } from '../../stores/useAuthStore.js';
import { formatDate } from '../../utils/formatters.js';
import { Card, CardHeader } from '../../components/ui/Card.jsx';
import { Button } from '../../components/ui/Button.jsx';
import { Field, Input, Select } from '../../components/ui/Input.jsx';
import { Modal } from '../../components/ui/Modal.jsx';

const ROLES = ['Owner', 'Admin', 'Staff', 'Viewer'];

export function UsersPage() {
  const queryClient = useQueryClient();
  const { activeOrgId, organizations } = useAuthStore();
  const activeOrg = organizations.find((o) => o.id === activeOrgId);
  const canManage = activeOrg?.role === 'Owner' || activeOrg?.role === 'Admin';
  const isOwner = activeOrg?.role === 'Owner';
  const availableRoles = isOwner ? ROLES : ROLES.filter((r) => r !== 'Owner');

  const [inviteOpen, setInviteOpen] = useState(false);
  const [email, setEmail] = useState('');
  const [role, setRole] = useState('Staff');
  const [pendingInviteUrl, setPendingInviteUrl] = useState('');

  const { data, isLoading } = useQuery({
    queryKey: ['org-members', activeOrgId],
    queryFn: () => apiRequest(`/organizations/${activeOrgId}/members`),
    enabled: Boolean(activeOrgId),
  });

  const invitationsQuery = useQuery({
    queryKey: ['org-invitations', activeOrgId],
    queryFn: () => apiRequest(`/organizations/${activeOrgId}/invitations`),
    enabled: Boolean(activeOrgId && canManage),
  });

  const inviteMutation = useMutation({
    mutationFn: (payload) => apiRequest(`/organizations/${activeOrgId}/members`, { method: 'POST', body: payload }),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ['org-members', activeOrgId] });
      queryClient.invalidateQueries({ queryKey: ['org-invitations', activeOrgId] });
      if (result.status === 'pending') {
        setPendingInviteUrl(`${window.location.origin}/invite#invite=${encodeURIComponent(result.invitationToken)}`);
        toast.info('Invitation created. Share the link with the invitee; email delivery is not configured.');
      } else {
        setInviteOpen(false);
        setEmail('');
        toast.success('Team member added to organization');
      }
    },
    onError: (err) => toast.error(err.message),
  });

  const revokeInvitationMutation = useMutation({
    mutationFn: (invitationId) => apiRequest(`/organizations/${activeOrgId}/invitations/${invitationId}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['org-invitations', activeOrgId] });
      toast.success('Invitation revoked');
    },
    onError: (err) => toast.error(err.message),
  });

  const roleMutation = useMutation({
    mutationFn: ({ memberId, nextRole }) =>
      apiRequest(`/organizations/${activeOrgId}/members/${memberId}`, { method: 'PUT', body: { role: nextRole } }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['org-members', activeOrgId] });
      toast.success('Member role updated');
    },
    onError: (err) => toast.error(err.message),
  });

  return (
    <div className="space-y-5 max-w-[1100px] mx-auto">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="font-display text-xl font-semibold text-[#111827]">User Management & RBAC</h2>
          <p className="text-sm text-[#64748B]">
            Organization-scoped access control for {activeOrg?.name || 'your workspace'}.
          </p>
        </div>
        {canManage && (
          <Button onClick={() => setInviteOpen(true)}>
            <UserPlus className="w-4 h-4" /> Add Team Member
          </Button>
        )}
      </div>

      <Card>
        <CardHeader title="Organization Members" subtitle="Role permissions enforced on every API request." />
        <div className="divide-y divide-slate-100">
          {isLoading ? (
            <div className="p-6 text-sm text-[#64748B]">Loading members...</div>
          ) : (
            (data?.items || []).map((m) => (
              <div key={m.id} className="px-5 py-3.5 flex flex-wrap items-center justify-between gap-4">
                <div>
                  <div className="text-sm font-semibold text-[#111827]">{m.fullName}</div>
                  <div className="text-xs text-[#64748B]">{m.email} · Joined {formatDate(m.created_at)}</div>
                </div>
                <div className="flex items-center gap-3">
                  <Shield className="w-4 h-4 text-slate-400" />
                  {canManage && (isOwner || m.role !== 'Owner') ? (
                    <Select
                      value={m.role}
                      onChange={(e) => roleMutation.mutate({ memberId: m.id, nextRole: e.target.value })}
                      className="w-32 h-8 text-xs"
                    >
                      {(isOwner ? ROLES : ROLES.filter((r) => r !== 'Owner')).map((r) => (
                        <option key={r} value={r}>{r}</option>
                      ))}
                    </Select>
                  ) : (
                    <span className="text-xs font-medium text-[#111827]">{m.role}</span>
                  )}
                </div>
              </div>
            ))
          )}
        </div>
      </Card>

      {canManage && (
        <Card>
          <CardHeader title="Pending Invitations" subtitle="Invitations expire after seven days and can be revoked here." />
          <div className="divide-y divide-slate-100">
            {(invitationsQuery.data?.items || []).length === 0 ? (
              <p className="p-5 text-sm text-[#64748B]">No pending invitations.</p>
            ) : invitationsQuery.data.items.map((invite) => (
              <div key={invite.id} className="px-5 py-3 flex items-center justify-between gap-3">
                <div>
                  <p className="text-sm font-medium text-[#111827]">{invite.email}</p>
                  <p className="text-xs text-[#64748B]">{invite.role} · expires {formatDate(invite.expiresAt)}</p>
                </div>
                <Button variant="secondary" disabled={revokeInvitationMutation.isPending} onClick={() => revokeInvitationMutation.mutate(invite.id)}>
                  <X className="w-3.5 h-3.5" /> Revoke
                </Button>
              </div>
            ))}
          </div>
        </Card>
      )}

      <Modal open={inviteOpen} onClose={() => { setInviteOpen(false); setPendingInviteUrl(''); }} title="Add Organization Member">
        <form
          onSubmit={(e) => {
            e.preventDefault();
            inviteMutation.mutate({ email, role });
          }}
          className="space-y-4"
        >
          <p className="text-sm text-[#64748B]">
            Registered users are added directly. New users receive a one-time invitation link and create their own account and password before accepting.
          </p>
          <Field label="Email Address" required>
            <Input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email Address" />
          </Field>
          <Field label="Role" required>
            <Select value={role} onChange={(e) => setRole(e.target.value)}>
              {availableRoles.map((r) => <option key={r} value={r}>{r}</option>)}
            </Select>
          </Field>
          {pendingInviteUrl && (
            <div className="space-y-2 rounded-lg border border-blue-200 bg-blue-50 p-3">
              <p className="text-xs text-blue-900">Email delivery is not configured. Copy this private link now; it will only be shown once and expires in seven days.</p>
              <Input readOnly value={pendingInviteUrl} aria-label="One-time invitation link" />
              <Button type="button" variant="secondary" onClick={async () => {
                try { await navigator.clipboard.writeText(pendingInviteUrl); toast.success('Invitation link copied'); }
                catch { toast.error('Could not copy the invitation link. Select and copy it manually.'); }
              }}><Copy className="w-3.5 h-3.5" /> Copy invitation link</Button>
            </div>
          )}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="secondary" onClick={() => { setInviteOpen(false); setPendingInviteUrl(''); }}>Close</Button>
            {!pendingInviteUrl && <Button type="submit" disabled={inviteMutation.isPending}>{inviteMutation.isPending ? 'Adding…' : 'Add Member'}</Button>}
          </div>
        </form>
      </Modal>
    </div>
  );
}
