/** @type {import('tailwindcss').Config} */
// Every colour is a CSS variable (src/styles/index.css), so light and dark mode change in one place.
// "rgb(var(--x) / <alpha-value>)" makes tints such as bg-sc-primary/10 work.
const c = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,jsx,ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        display: ["Inter", "system-ui", "-apple-system", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "monospace"],
      },
      fontSize: {
        // Slightly larger than Tailwind's 12px: most of the interface text uses it.
        xs: ["0.8125rem", { lineHeight: "1.2rem" }],
      },
      colors: {
        sc: {
          primary: c("sc-primary-rgb"),
          "primary-hover": c("sc-primary-hover-rgb"),
          secondary: c("sc-secondary-rgb"),
          bg: c("sc-bg-rgb"),
          surface: c("sc-surface-rgb"),
          elevated: c("sc-elevated-rgb"),
          text: c("sc-text-rgb"),
          muted: c("sc-muted-rgb"),
          border: c("sc-border-rgb"),
          danger: c("sc-danger-rgb"),
          warning: c("sc-warning-rgb"),
          success: c("sc-success-rgb"),
          nav: c("sc-nav-rgb"),
        },
      },
      // Text needs more contrast than fills: the same names, with a readable step for each theme.
      textColor: {
        sc: {
          primary: c("sc-primary-text-rgb"),
          secondary: c("sc-secondary-text-rgb"),
          text: c("sc-text-rgb"),
          muted: c("sc-muted-rgb"),
          danger: c("sc-danger-text-rgb"),
          warning: c("sc-warning-text-rgb"),
          success: c("sc-success-text-rgb"),
        },
      },
      boxShadow: {
        clinical: "0 1px 2px rgb(17 24 39 / 0.04), 0 10px 28px -18px rgb(17 24 39 / 0.18)",
        "clinical-lg": "0 2px 6px rgb(17 24 39 / 0.05), 0 24px 48px -20px rgb(17 24 39 / 0.22)",
      },
    },
  },
  plugins: [],
};
