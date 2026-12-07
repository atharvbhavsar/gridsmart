/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      gridTemplateColumns: {
        24: "repeat(24, minmax(0, 1fr))",
      },
      colors: {
        grid: {
          slate: "#0f172a",
          accent: "#0284c7",
          emerald: "#059669",
          amber: "#d97706",
          rose: "#dc2626",
        },
      },
    },
  },
  plugins: [],
};
