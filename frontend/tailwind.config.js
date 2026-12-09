/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  theme: {
    extend: {
      colors: {
        background: 'var(--bg)',
        foreground: 'var(--ink)',
        primary: {
          DEFAULT: 'var(--accent)',
          foreground: 'var(--on-accent)',
        },
        secondary: {
          DEFAULT: 'var(--accent-ink)',
          foreground: 'var(--on-accent)',
        },
        destructive: {
          DEFAULT: 'var(--danger)',
          foreground: 'var(--on-accent)',
        },
        success: {
          DEFAULT: 'var(--positive)',
          foreground: 'var(--on-accent)',
        },
        muted: {
          DEFAULT: 'var(--surface-2)',
          foreground: 'var(--muted)',
        },
        card: {
          DEFAULT: 'var(--surface)',
          foreground: 'var(--ink)',
        },
        border: 'var(--line)',
        ring: 'var(--accent)',
        input: 'var(--line-strong)',
        accent: 'var(--accent)',
        'accent-foreground': 'var(--on-accent)',
        'ring-offset-background': 'var(--bg)',
      },
      fontFamily: {
        sans: ['Anuphan', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
      borderRadius: {
        lg: '1rem',
        md: '0.75rem',
        sm: '0.5rem',
      },
      boxShadow: {
        'glow-orange': '0 0 15px rgba(255,140,0,0.3)',
      },
    },
  },
  plugins: [],
}
