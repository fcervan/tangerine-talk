"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import type { ProviderCatalogItem } from "@/lib/api";

import ProviderIcon from "./provider-icons";

interface Props {
  value: string;
  options: ProviderCatalogItem[];
  onChange: (slug: string) => void;
  disabledReasons?: Record<string, string>;
  placeholder: string;
  id?: string;
  label?: string;
  locale?: string;
}

/** Combobox acessível: ícone à esquerda, ordem alfabética e navegação por teclado. */
export default function ProviderSelect({
  value,
  options,
  onChange,
  disabledReasons = {},
  placeholder,
  id = "provider-select",
  label,
  locale = "pt-BR",
}: Props) {
  const [open, setOpen] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLUListElement>(null);
  const typeahead = useRef<{ buffer: string; at: number }>({ buffer: "", at: 0 });

  const sorted = useMemo(() => {
    const collator = new Intl.Collator(locale, { sensitivity: "base" });
    return [...options].sort((a, b) => collator.compare(a.label, b.label));
  }, [options, locale]);

  const selected = sorted.find((item) => item.slug === value) ?? null;

  useEffect(() => {
    if (!open) return;
    function onPointerDown(event: MouseEvent) {
      const target = event.target as Node;
      if (
        !buttonRef.current?.contains(target) &&
        !listRef.current?.contains(target)
      ) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", onPointerDown);
    return () => document.removeEventListener("mousedown", onPointerDown);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const index = sorted.findIndex((item) => item.slug === value);
    setActiveIndex(index >= 0 ? index : 0);
  }, [open, sorted, value]);

  function openList() {
    setOpen(true);
  }

  function closeList() {
    setOpen(false);
  }

  function select(slug: string) {
    onChange(slug);
    setOpen(false);
    buttonRef.current?.focus();
  }

  /** Busca incremental: digitar "gr" leva até "Groq". */
  function jumpToTyped(prefix: string) {
    const match = sorted.findIndex((item) =>
      item.label.toLocaleLowerCase(locale).startsWith(prefix.toLocaleLowerCase(locale)),
    );
    if (match >= 0) setActiveIndex(match);
  }

  function onKeyDown(event: React.KeyboardEvent) {
    if (!open) {
      if (event.key === "ArrowDown" || event.key === "Enter" || event.key === " ") {
        event.preventDefault();
        openList();
        return;
      }
      if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
        const now = Date.now();
        const buffer =
          now - typeahead.current.at > 800 ? event.key : typeahead.current.buffer + event.key;
        typeahead.current = { buffer, at: now };
        openList();
        jumpToTyped(buffer);
      }
      return;
    }
    if (event.key === "Escape") {
      event.preventDefault();
      closeList();
      buttonRef.current?.focus();
      return;
    }
    if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
      const now = Date.now();
      const buffer =
        now - typeahead.current.at > 800 ? event.key : typeahead.current.buffer + event.key;
      typeahead.current = { buffer, at: now };
      jumpToTyped(buffer);
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((current) => Math.min(current + 1, sorted.length - 1));
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((current) => Math.max(current - 1, 0));
      return;
    }
    if (event.key === "Home") {
      event.preventDefault();
      setActiveIndex(0);
      return;
    }
    if (event.key === "End") {
      event.preventDefault();
      setActiveIndex(Math.max(sorted.length - 1, 0));
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      const option = sorted[activeIndex];
      if (option && !disabledReasons[option.slug]) {
        select(option.slug);
      }
    }
  }

  const listId = `${id}-listbox`;
  const activeOption = sorted[activeIndex];

  return (
    <div className="relative">
      <button
        ref={buttonRef}
        id={id}
        type="button"
        role="combobox"
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={listId}
        aria-label={label}
        aria-activedescendant={
          open && activeOption ? `${id}-option-${activeOption.slug}` : undefined
        }
        onClick={() => (open ? closeList() : openList())}
        onKeyDown={onKeyDown}
        className="mt-1.5 flex w-full items-center gap-2 rounded-xl border border-line bg-white px-3 py-2.5 text-left text-sm text-ink transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
      >
        {selected ? <ProviderIcon slug={selected.slug} size={24} /> : null}
        <span className={`flex-1 truncate ${selected ? "" : "text-body/70"}`}>
          {selected ? selected.label : placeholder}
        </span>
        <svg
          width="16"
          height="16"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          aria-hidden
          className={`shrink-0 text-body transition-transform ${open ? "rotate-180" : ""}`}
        >
          <path d="m6 9 6 6 6-6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </button>

      {open && (
        <ul
          ref={listRef}
          id={listId}
          role="listbox"
          aria-label={label}
          className="absolute z-30 mt-1 max-h-64 w-full overflow-auto rounded-xl border border-line bg-white py-1 shadow-lift"
        >
          {sorted.length === 0 && (
            <li className="px-3 py-2 text-sm text-body">—</li>
          )}
          {sorted.map((item, index) => {
            const reason = disabledReasons[item.slug];
            const selectedNow = item.slug === value;
            return (
              <li
                key={item.slug}
                id={`${id}-option-${item.slug}`}
                role="option"
                aria-selected={selectedNow}
                aria-disabled={reason ? true : undefined}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => (reason ? undefined : select(item.slug))}
                className={`flex items-center gap-2 px-3 py-2 text-sm ${
                  reason
                    ? "cursor-not-allowed text-body/50"
                    : "cursor-pointer text-ink hover:bg-tangerine-soft"
                } ${index === activeIndex && !reason ? "bg-tangerine-soft" : ""}`}
              >
                <ProviderIcon slug={item.slug} size={22} />
                <span className="flex-1 truncate">{item.label}</span>
                {reason ? (
                  <span className="text-[11px] text-body/70">{reason}</span>
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
