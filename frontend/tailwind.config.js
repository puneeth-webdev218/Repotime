/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      colors: {
        background: "#090d16",
        surface: "#0f1624",
        panel: "#141c2f",
        border: "#1f2a44",
      },
    },
  },
  plugins: [require("tailwindcss-animate")],
};
