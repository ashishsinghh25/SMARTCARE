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
          // Always dark, in both themes: the picture band, the footer, the login picture.
          night: "#050b18",
          accent: c("sc-accent-rgb"),
        },
      },
      // Text needs more contrast than fills: the same names, with a readable step for each theme.
      textColor: {
        sc: {
          primary: c("sc-primary-text-rgb"),
          secondary: c("sc-secondary-text-rgb"),
          accent: c("sc-accent-rgb"),
          text: c("sc-text-rgb"),
          muted: c("sc-muted-rgb"),
          danger: c("sc-danger-text-rgb"),
          warning: c("sc-warning-text-rgb"),
          success: c("sc-success-text-rgb"),
        },
      },
      boxShadow: {
        clinical: "0 1px 2px rgb(10 24 60 / 0.04), 0 12px 30px -20px rgb(10 24 60 / 0.25)",
        "clinical-lg": "0 2px 6px rgb(10 24 60 / 0.06), 0 26px 52px -22px rgb(10 24 60 / 0.35)",
      },
    },
  },
  plugins: [],
};
