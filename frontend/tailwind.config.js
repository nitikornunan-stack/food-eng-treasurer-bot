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
        background: '#021510',
        foreground: '#e8f4ef',
        primary: {
          DEFAULT: '#ff8c00',
          foreground: '#000000',
        },
        secondary: {
          DEFAULT: '#2dd4bf',
          foreground: '#000000',
        },
        destructive: {
          DEFAULT: '#ff6b6b',
          foreground: '#000000',
        },
        success: {
          DEFAULT: '#22c55e',
          foreground: '#000000',
        },
        muted: {
          DEFAULT: '#062218',
          foreground: '#94a3b8',
        },
        card: {
          DEFAULT: '#062218',
          foreground: '#e8f4ef',
        },
        border: 'rgba(45,212,191,0.14)',
        ring: '#ff8c00',
        input: 'rgba(45,212,191,0.2)',
        accent: '#ff8c00',
        'accent-foreground': '#000000',
        'ring-offset-background': '#021510',
      },
      fontFamily: {
        sans: ['Kanit', 'Noto Sans Thai', 'Segoe UI', 'Roboto', 'sans-serif'],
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
