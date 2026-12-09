/** Compartilha um texto: Web Share quando existe, senão copia para a área de transferência. */
export async function shareText(
  title: string,
  text: string,
  url?: string,
): Promise<"shared" | "copied" | "failed"> {
  const payload = { title, text: url ? `${text} ${url}` : text };
  try {
    if (typeof navigator !== "undefined" && navigator.share) {
      await navigator.share(payload);
      return "shared";
    }
    await navigator.clipboard.writeText(payload.text);
    return "copied";
  } catch {
    return "failed";
  }
}
