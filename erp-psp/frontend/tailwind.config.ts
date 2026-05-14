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
        mono: ["var(--mono)", "JetBrains Mono", "ui-monospace", "monospace"],
        sans: ["PT Root UI", "Clear Sans", "-apple-system", "BlinkMacSystemFont", "system-ui", "sans-serif"],
        display: ["PT Root UI", "Clear Sans", "sans-serif"],
      },
      colors: {
        // Finance workspace — light palette
        fin: {
          bg0: "#eceef2",
          bg1: "#fbfbfa",
          bg2: "#f4f5f3",
          border: "#e2e4df",
          border2: "#c8ccc4",
          accent: "#0e1814",
          "green-dk": "#085a37",
          "green-md": "#0f7a4d",
          "green-bg": "#e6f4ec",
          teal: "#0d7d6d",
          "teal-bg": "#deeeec",
          amber: "#9a6300",
          "amber-bg": "#fbf1d8",
          "red-dk": "#7a1812",
          "red-md": "#b3261e",
          "red-bg": "#fbe7e5",
          "blue-dk": "#1e3a8a",
          "blue-md": "#1d4ed8",
          "blue-bg": "#e7edfb",
          text0: "#16201d",
          text1: "#3a4540",
          text2: "#6a736e",
          text3: "#9aa094",
        },
        // CFO workspace — dark palette
        cfo: {
          bg0: "#0a1116",
          bg1: "#0f1820",
          bg2: "#16232e",
          bg3: "#1d2c39",
          border: "#22343f",
          border2: "#324656",
          blue: "#5d9dff",
          "blue-dim": "#1d4ed8",
          teal: "#3dd9a8",
          "teal-dim": "#0d7d6d",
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
