/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        desk: "#EDF0F3", ink: "#19202B", soft: "#5B6675", line: "#D5DBE2",
        redline: "#C23B2E", marker: "#D9A21F", note: "#4E6A85", pass: "#1F7A5C",
      },
      fontFamily: {
        serif: ["Newsreader", "Georgia", "serif"],
        sans: ["IBM Plex Sans", "system-ui", "sans-serif"],
        mono: ["IBM Plex Mono", "ui-monospace", "monospace"],
      },
    },
  },
  plugins: [],
};
