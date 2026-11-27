/** @type {import('tailwindcss').Config} */
export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        primary: '#00d9ff',
        success: '#00ff88',
        warning: '#ffaa00',
        danger: '#ff3366',
        dark: {
          DEFAULT: '#0a0e1a',
          card: '#141824',
          darker: '#050812',
        },
        border: '#1e2433',
      },
      fontFamily: {
        sans: ['Inter', 'system-ui', 'sans-serif'],
        mono: ['JetBrains Mono', 'monospace'],
      },
    },
  },
  plugins: [],
}