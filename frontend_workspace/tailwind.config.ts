import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        accent: { DEFAULT: "#1b5c4a", foreground: "#ffffff" },
        destructive: { DEFAULT: "#d9480f", foreground: "#ffffff" },
        muted: { DEFAULT: "#f1ece0", foreground: "#4a4a4a" },
        card: { DEFAULT: "#fffaf2", foreground: "#1a1a1a" },
        border: "rgba(0,0,0,0.10)",
        ring: "#1b5c4a",
      },
      fontFamily: {
        sans: ["Space Grotesk", "sans-serif"],
        serif: ["Instrument Serif", "serif"],
      },
      keyframes: {
        shimmer: { "100%": { transform: "translateX(100%)" } },
      },
      animation: {
        shimmer: "shimmer 1.5s infinite",
      },
    },
  },
  plugins: [],
};

export default config;
