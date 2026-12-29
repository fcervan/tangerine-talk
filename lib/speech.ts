/**
 * Prepara o texto para a voz do navegador sem alterar a transcrição.
 * Espelha `api/app/providers/speech_text.py`: sequências longas de dígitos
 * (telefones/códigos) são faladas dígito a dígito.
 */

// Telefones formatados: "(11) 99377-4082", "+55 11 99377-4082", "555-123-4567".
const PHONE_FORMATTED =
  /(^|[^\d+])((?:\+\s*\d{1,3}[\s.-]*)?(?:\(\s*\d{2,4}\s*\)[\s.-]*|\d{2,4}[\s.-]+)?\d{3,5}[\s.-]+\d{3,5}(?:[\s.-]+\d{2,4})?)(?!\d)/g;
const DIGIT_RUN = /(^|[^\d])(\d{7,})(?!\d)/g;

function formatPhone(raw: string): string {
  const digits = raw.replace(/\D/g, "");
  if (digits.length < 9) return raw;
  const prefix = raw.trimStart().startsWith("+") ? "+" : "";
  return prefix + digits.split("").join(" ");
}

export function spokenTextForTts(text: string): string {
  if (!text) return text;
  const formatted = text.replace(
    PHONE_FORMATTED,
    (_match: string, prefix: string, phone: string) => prefix + formatPhone(phone),
  );
  return formatted.replace(
    DIGIT_RUN,
    (_match: string, prefix: string, digits: string) =>
      prefix + digits.split("").join(" "),
  );
}
