import { StarIcon } from "@/components/icons";

/** Maestria da lição: 3 estrelas, das quais `value` foram conquistadas. */
export default function Stars({
  value,
  size = 14,
  label,
}: {
  value: number;
  size?: number;
  label?: string;
}) {
  return (
    <span
      className="inline-flex items-center gap-0.5"
      role="img"
      aria-label={label ?? `${value} de 3 estrelas`}
    >
      {[0, 1, 2].map((index) => (
        <StarIcon
          key={index}
          size={size}
          className={
            index < value ? "fill-tangerine text-tangerine" : "text-tangerine-tint"
          }
        />
      ))}
    </span>
  );
}
