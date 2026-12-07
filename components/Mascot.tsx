/** Mascote oficial do redesign: laranja com folha, olhos e sorriso. */
export default function Mascot({
  size = 48,
  className = "",
}: {
  size?: number;
  className?: string;
}) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      className={className}
      aria-hidden="true"
    >
      <path d="M33 12c2-6 8-9 14-8-1 6-6 10-14 8Z" className="fill-ink" />
      <path
        d="M34 11.5c3-4 7-6 11-6.3"
        className="stroke-tangerine-soft"
        strokeWidth="1.5"
        fill="none"
        strokeLinecap="round"
      />
      <circle
        cx="32"
        cy="37"
        r="24"
        className="fill-tangerine stroke-ink"
        strokeWidth="3"
      />
      <ellipse
        cx="22"
        cy="28"
        rx="5"
        ry="3"
        className="fill-tangerine-light"
        opacity="0.8"
      />
      <circle
        cx="24.5"
        cy="35"
        r="4.2"
        className="fill-white stroke-ink"
        strokeWidth="2"
      />
      <circle
        cx="39.5"
        cy="35"
        r="4.2"
        className="fill-white stroke-ink"
        strokeWidth="2"
      />
      <circle cx="25.5" cy="35.5" r="2" className="fill-ink" />
      <circle cx="40.5" cy="35.5" r="2" className="fill-ink" />
      <path d="M24 44c4 5 12 5 16 0" className="fill-ink" />
    </svg>
  );
}
