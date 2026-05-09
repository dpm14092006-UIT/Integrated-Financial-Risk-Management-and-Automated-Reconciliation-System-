import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./app/**/*.{ts,tsx}",
    "./components/**/*.{ts,tsx}",
    "./hooks/**/*.{ts,tsx}",
  ],
  theme: {
    extend: {
      fontFamily: {
        mono: ["var(--font-mono)", "IBM Plex Mono", "ui-monospace", "monospace"],
        display: ["var(--font-display)", "Syne", "sans-serif"],
      },
      colors: {
        // Finance workspace — light palette
        fin: {
          bg0: "#f4f6f9",
          bg1: "#ffffff",
          bg2: "#f0f3f7",
          border: "#dde3ea",
          border2: "#c5cfd9",
          "green-dk": "#0c5c3a",
          "green-md": "#1a7a50",
          "green-bg": "#e6f7ef",
          teal: "#0a7c6a",
          "teal-bg": "#e0f5f0",
          amber: "#8a5200",
          "amber-bg": "#fff3d6",
          "red-dk": "#7a1f1f",
          "red-md": "#c03030",
          "red-bg": "#fdeaea",
          "blue-dk": "#0c447c",
          "blue-md": "#185fa5",
          "blue-bg": "#e6f1fb",
          text0: "#111827",
          text1: "#374151",
          text2: "#6b7280",
          text3: "#9ca3af",
        },
        // CFO workspace — dark palette
        cfo: {
          bg0: "#080d14",
          bg1: "#0d1520",
          bg2: "#111d2e",
          bg3: "#162236",
          border: "#1e3048",
          border2: "#2a4060",
          blue: "#1e90ff",
          "blue-dim": "#0d4a8a",
          teal: "#00d4a8",
          "teal-dim": "#005c4a",
          red: "#ff4a4a",
          "red-dim": "#5c1010",
          amber: "#f5a623",
          "amber-dim": "#5c3a00",
          green: "#39d98a",
          "green-dim": "#0a4a28",
          text0: "#e8f0f8",
          text1: "#8fa8c0",
          text2: "#4a6880",
        },
      },
      keyframes: {
        "pulse-soft": {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.4" },
        },
      },
      animation: {
        "pulse-soft": "pulse-soft 1.5s ease-in-out infinite",
      },
      letterSpacing: {
        widest2: "0.08em",
        widest3: "0.12em",
      },
    },
  },
  plugins: [],
};

export default config;
