import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        /* Tokens exatos do redesign (Lovable), com suporte a opacidade. */
        tangerine: {
          DEFAULT: "oklch(67.5% 0.214 40.5 / <alpha-value>)",
          light: "oklch(72% 0.18 44 / <alpha-value>)",
          dark: "oklch(58% 0.19 38 / <alpha-value>)",
          darker: "oklch(52% 0.17 38 / <alpha-value>)",
          lightBg: "oklch(94% 0.035 50 / <alpha-value>)",
          tint: "oklch(94% 0.035 50 / <alpha-value>)",
          soft: "oklch(98% 0.015 55 / <alpha-value>)",
        },
        ink: "oklch(18% 0 0 / <alpha-value>)",
        body: "oklch(42% 0 0 / <alpha-value>)",
        bodyLight: "oklch(53% 0 0 / <alpha-value>)",
        mist: "oklch(97.5% 0.002 286 / <alpha-value>)",
        line: "oklch(94% 0 0 / <alpha-value>)",
      },
      fontFamily: { sans: ["Poppins", "system-ui", "sans-serif"] },
      boxShadow: {
        card: "0 10px 30px oklch(18% 0 0 / 0.06)",
        lift: "0 18px 40px oklch(18% 0 0 / 0.10)",
        cta: "0 12px 28px oklch(67% 0.21 41 / 0.35)",
      },
      borderRadius: { pill: "999px" },
      transitionTimingFunction: { brand: "cubic-bezier(0.22, 1, 0.36, 1)" },
    },
  },
  plugins: [],
};

export default config;
