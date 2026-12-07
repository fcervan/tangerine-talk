/** Renderiza `<hl>…</hl>` como o destaque laranja dos títulos. */
export default function RichText({ text }: { text: string }) {
  const parts = text.split(/(<hl>[\s\S]*?<\/hl>)/g);
  return (
    <>
      {parts.map((part, index) => {
        if (part.startsWith("<hl>") && part.endsWith("</hl>")) {
          return (
            <span key={index} className="hl">
              {part.slice(4, -5)}
            </span>
          );
        }
        return <span key={index}>{part}</span>;
      })}
    </>
  );
}
