/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        navy: {
          50: '#f0f4f9',
          100: '#d9e3f0',
          200: '#b3c7e1',
          300: '#80a1cc',
          400: '#4d7ab5',
          500: '#27599b',
          600: '#1a4278',
          700: '#122f59',
          800: '#0f2544',
          900: '#0a1930',
        },
      },
    },
  },
  plugins: [],
};
