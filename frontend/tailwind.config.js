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
      // 整体上调界面字号层级：功能按钮与说明文字保持 14px 起步，说明层级 12/13px，小徽标不低于 11px。
      fontSize: {
        xs: ["14px", { lineHeight: "20px" }],
        sm: ["15px", { lineHeight: "24px" }],
        base: ["17px", { lineHeight: "26px" }],
        lg: ["20px", { lineHeight: "28px" }],
        xl: ["22px", { lineHeight: "30px" }],
        "2xl": ["26px", { lineHeight: "34px" }],
      },
    },
  },
  plugins: [],
};
