import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export const useAuthStore = create(
  persist(
    (set) => ({
      user: null,
      githubToken: null,
      isAuthenticated: false,

      login: (user, token) => set({
        user,
        githubToken: token,
        isAuthenticated: true
      }),

      logout: () => set({
        user: null,
        githubToken: null,
        isAuthenticated: false
      }),

      updateUser: (updates) => set((state) => ({
        user: { ...state.user, ...updates }
      })),
    }),
    {
      name: 'aegis-auth-storage',
    }
  )
);