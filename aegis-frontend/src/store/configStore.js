import { create } from 'zustand';
import { persist } from 'zustand/middleware';

export const useConfigStore = create(
  persist(
    (set) => ({
      selectedRepo: null,
      geminiKey: null,

      setRepo: (repo) => set({ selectedRepo: repo }),
      setGeminiKey: (key) => set({ geminiKey: key }),

      clearConfig: () => set({
        selectedRepo: null,
        geminiKey: null
      }),
    }),
    {
      name: 'aegis-config-storage',
    }
  )
);