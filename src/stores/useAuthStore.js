import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export const useAuthStore = create(
  persist(
    (set, get) => ({
      accessToken: null,
      refreshToken: null,
      user: null,
      organizations: [],
      activeOrgId: null,

      setSession: ({ accessToken, refreshToken, user, organizations }) => {
        const currentOrg = get().activeOrgId;
        const hasCurrent = organizations?.some((o) => o.id === currentOrg);
        set({
          accessToken,
          refreshToken,
          user,
          organizations: organizations || [],
          activeOrgId: hasCurrent ? currentOrg : organizations?.[0]?.id || null,
        });
      },

      setTokens: (accessToken, refreshToken) => set({ accessToken, refreshToken }),

      setOrganizations: (organizations) => {
        const currentOrg = get().activeOrgId;
        const hasCurrent = organizations?.some((o) => o.id === currentOrg);
        set({
          organizations: organizations || [],
          activeOrgId: hasCurrent ? currentOrg : organizations?.[0]?.id || null,
        });
      },

      setActiveOrgId: (activeOrgId) => set({ activeOrgId }),

      logout: () =>
        set({
          accessToken: null,
          refreshToken: null,
          user: null,
          organizations: [],
          activeOrgId: null,
        }),
    }),
    {
      name: 'billcraft-auth-storage',
    }
  )
);
