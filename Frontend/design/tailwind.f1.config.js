/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: 'var(--ink)',
        panel: 'var(--panel)',
        line: 'var(--line)',
        text: 'var(--text)',
        muted: 'var(--muted)',
        red: 'var(--red)',
      },
      fontFamily: {
        sans: ['Barlow', 'system-ui', 'sans-serif'],
        heading: ['Barlow Condensed', 'Barlow', 'sans-serif'],
      },
      screens: {
        xs: '475px',
        sm: '640px',
        md: '768px',
        lg: '1024px',
        xl: '1280px',
      },
    },
  },
  plugins: [],
};
