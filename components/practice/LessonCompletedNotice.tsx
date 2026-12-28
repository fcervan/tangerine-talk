"use client";

import { useI18n } from "@/components/LocaleProvider";

/**
 * Aviso de lição concluída compartilhado pelas quatro telas de prática.
 *
 * A lição fecha quando o último exercício dela é tentado, não importa em qual
 * habilidade — antes só os testes mostravam o bônus de XP.
 */
export default function LessonCompletedNotice({ xp }: { xp: number | null }) {
  const { t } = useI18n();
  if (xp === null) return null;
  return (
    <p
      aria-live="polite"
      className="mt-4 rounded-2xl bg-tangerine-soft p-4 text-[15px] font-semibold text-tangerine-darker"
    >
      {t("practice.lessonCompleted", { xp })}
    </p>
  );
}
