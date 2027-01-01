/** @type {import('tailwindcss').Config} */
export default {
  content: ["./workbench.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      // P2-3：纸墨语义色改为 CSS 变量（三通道 RGB，支持 /10 等透明度修饰），
      // 由 styles.css 的 :root 与 html[data-theme] 块共同定义；默认仍是纸张主题。
      colors: {
        canvas: "rgb(var(--c-canvas) / <alpha-value>)",
        paper: "rgb(var(--c-paper) / <alpha-value>)",
        sidebar: "rgb(var(--c-sidebar) / <alpha-value>)",
        ink: "rgb(var(--c-ink) / <alpha-value>)",
        muted: "rgb(var(--c-muted) / <alpha-value>)",
        line: "rgb(var(--c-line) / <alpha-value>)",
        accent: "rgb(var(--c-accent) / <alpha-value>)",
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
