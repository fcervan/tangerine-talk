"use client";

import ProgressBar from "@/components/ui/ProgressBar";
import RichText from "@/components/ui/RichText";

export default function PracticeHeader({
  eyebrow,
  title,
  subtitle,
  value,
  progressLabel,
}: {
  eyebrow: string;
  title: string;
  subtitle: string;
  /** 0–1 */
  value: number;
  progressLabel: string;
}) {
  return (
    <div className="mb-6">
      <ProgressBar value={value} label={progressLabel} />
      <div className="mt-6">
        <p className="eyebrow mb-2">{eyebrow}</p>
        <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
          <RichText text={title} />
        </h1>
        <p className="mt-3 max-w-xl text-[15px] leading-relaxed text-body">{subtitle}</p>
      </div>
    </div>
  );
}
