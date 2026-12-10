/** @type {import('tailwindcss').Config} */
export default {
  content: ["./workbench.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#efede7",
        paper: "#fbfaf6",
        sidebar: "#f5f3ed",
        ink: "#292b28",
        muted: "#858278",
        line: "#dedbd2",
        accent: "#a24d38",
      },
      fontFamily: {
        ui: ["Noto Sans SC", "Microsoft YaHei", "sans-serif"],
        manuscript: ["Noto Serif SC", "Source Han Serif SC", "Songti SC", "serif"],
      },
    },
  },
  plugins: [],
};
