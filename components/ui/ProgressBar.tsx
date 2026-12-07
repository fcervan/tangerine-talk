export default function ProgressBar({
  value,
  label,
  className = "",
}: {
  /** 0–1 */
  value: number;
  label: string;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(1, value));
  return (
    <div
      className={`h-2.5 w-full overflow-hidden rounded-pill bg-tangerine-tint ${className}`}
      role="progressbar"
      aria-label={label}
      aria-valuenow={Math.round(clamped * 100)}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div
        className="h-full origin-left rounded-pill bg-tangerine transition-transform duration-500"
        style={{ transform: `scaleX(${clamped})` }}
      />
    </div>
  );
}
