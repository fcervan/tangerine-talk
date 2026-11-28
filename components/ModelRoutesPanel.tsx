"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import {
  apiFetch,
  type ModelRouteInput,
  type ModelRoutesPayload,
  type ProviderCatalogItem,
  type ProviderCredential,
  type ProviderKeyInput,
  type ProviderList,
  type ProviderRole,
  type ProviderRoute,
  type ProviderTestResult,
} from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";

import { useI18n } from "./LocaleProvider";
import ProviderSelect from "./ProviderSelect";

/** Papéis ativos: texto, áudio e imagem. */
const ROLES: ProviderRole[] = ["text", "stt", "tts", "image"];

/** Motor de voz local: sem chave, sem modelo — só a voz. */
const LOCAL_TTS_PROVIDER = "kokoro";

const ROLE_CAPABILITY: Record<ProviderRole, string> = {
  text: "chat",
  stt: "stt",
  tts: "tts",
  image: "image",
};

const ROLE_REQUIRED: Record<ProviderRole, boolean> = {
  text: true,
  stt: false,
  tts: false,
  image: false,
};

interface RouteDraft {
  provider: string;
  model: string;
  voice: string | null;
}

export interface ModelRoutesValue {
  provider_keys: ProviderKeyInput[];
  model_routes: ModelRoutesPayload;
}

interface Props {
  mode: "onboarding" | "manage";
  /** Idioma estudado: define a voz de TTS e quem cobre o idioma. */
  language: string;
  data?: ProviderList | null;
  onValue?: (value: ModelRoutesValue) => void;
}

function emptyRoutes(): Record<ProviderRole, RouteDraft[]> {
  return { text: [emptyRow()], stt: [emptyRow()], tts: [emptyRow()], image: [] };
}

function emptyRow(): RouteDraft {
  return { provider: "", model: "", voice: null };
}

function voicesFor(
  item: ProviderCatalogItem | undefined,
  language: string,
): ProviderCatalogItem["voices"] {
  if (!item) return [];
  const base = language.split("-", 1)[0].toLowerCase();
  return item.voices.filter(
    (voice) =>
      voice.language === "multi" ||
      voice.language === language ||
      voice.language.split("-", 1)[0].toLowerCase() === base,
  );
}

function coversLanguage(
  item: ProviderCatalogItem,
  role: ProviderRole,
  language: string,
): boolean {
  const list =
    role === "tts" ? item.tts_languages : role === "stt" ? item.stt_languages : null;
  if (!list) return true;
  if (list.includes(language)) return true;
  const base = language.split("-", 1)[0].toLowerCase();
  return list.some((code) => code.split("-", 1)[0].toLowerCase() === base);
}

export default function ModelRoutesPanel({ mode, language, data = null, onValue }: Props) {
  const { t, locale } = useI18n();
  const [catalog, setCatalog] = useState<ProviderCatalogItem[]>(data?.catalog ?? []);
  const [credentials, setCredentials] = useState<ProviderCredential[]>(data?.items ?? []);
  const [routes, setRoutes] = useState<Record<ProviderRole, RouteDraft[]>>(emptyRoutes());
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [loaded, setLoaded] = useState(data !== null);
  const [testing, setTesting] = useState("");
  const [localAvailable, setLocalAvailable] = useState(data?.local_tts_available ?? true);
  const [previewImage, setPreviewImage] = useState<Record<string, string>>({});
  const dismissedLocal = useRef(false);

  useEffect(() => {
    if (data) {
      setCatalog(data.catalog);
      setCredentials(data.items);
      setRoutes(fromServer(data.routes));
      setLocalAvailable(data.local_tts_available);
      setLoaded(true);
    }
  }, [data]);

  useEffect(() => {
    if (loaded) return;
    let active = true;
    apiFetch<ProviderList>("/me/providers")
      .then((value) => {
        if (!active) return;
        setCatalog(value.catalog);
        setCredentials(value.items);
        setRoutes(fromServer(value.routes));
        setLocalAvailable(value.local_tts_available);
        setLoaded(true);
      })
      .catch(() => {
        if (active) setLoaded(true);
      });
    return () => {
      active = false;
    };
  }, [loaded]);

  const catalogBySlug = useMemo(() => {
    const map: Record<string, ProviderCatalogItem> = {};
    catalog.forEach((item) => {
      map[item.slug] = item;
    });
    return map;
  }, [catalog]);

  const credentialBySlug = useMemo(() => {
    const map: Record<string, ProviderCredential> = {};
    credentials.forEach((item) => {
      map[item.provider] = item;
    });
    return map;
  }, [credentials]);

  const value = useMemo<ModelRoutesValue>(() => {
    const providerKeys: ProviderKeyInput[] = Object.entries(keys)
      .filter(([, token]) => token.trim().length > 0)
      .map(([provider, token]) => ({ provider, api_key: token.trim() }));

    const modelRoutes: Record<string, ModelRouteInput[]> = {};
    ROLES.forEach((role) => {
      modelRoutes[role] = routes[role]
        .filter((row) => row.provider)
        .map((row) => ({
          provider: row.provider,
          model:
            row.model.trim() ||
            catalogBySlug[row.provider]?.role_models?.[role] ||
            catalogBySlug[row.provider]?.default_model ||
            "",
          voice: row.voice,
        }));
    });
    return { provider_keys: providerKeys, model_routes: { routes: modelRoutes } };
  }, [keys, routes, catalogBySlug]);

  useEffect(() => {
    onValue?.(value);
  }, [value, onValue]);

  const updateRow = useCallback(
    (role: ProviderRole, index: number, patch: Partial<RouteDraft>) => {
      setRoutes((current) => {
        const next = { ...current, [role]: [...current[role]] };
        next[role][index] = { ...next[role][index], ...patch };
        return next;
      });
    },
    [],
  );

  function selectProvider(role: ProviderRole, index: number, slug: string) {
    const item = catalogBySlug[slug];
    const row = routes[role][index];
    const patch: Partial<RouteDraft> = { provider: slug };
    const suggested = item?.role_models?.[role] ?? item?.default_model ?? "";
    if (!row.model || !item || row.model === item.default_model) {
      patch.model = suggested;
    }
    if (role === "tts") {
      const voices = voicesFor(item, language);
      patch.voice = voices[0]?.id ?? null;
    }
    updateRow(role, index, patch);
  }

  /* No onboarding, o motor local entra como voz padrão: é grátis e cobre
     todos os idiomas do produto. O usuário pode trocar ou remover. */
  useEffect(() => {
    if (mode !== "onboarding" || !loaded || dismissedLocal.current) return;
    const local = catalogBySlug[LOCAL_TTS_PROVIDER];
    if (!local) return;
    const voice = voicesFor(local, language)[0]?.id ?? null;
    if (!voice) return;
    setRoutes((current) => {
      const rows = current.tts;
      const first = rows[0];
      if (first?.provider === LOCAL_TTS_PROVIDER) {
        if (!voice || voice === first.voice) return current;
        const next = { ...current, tts: [...rows] };
        next.tts[0] = { ...first, voice };
        return next;
      }
      if (first?.provider) return current;
      const next = { ...current, tts: [...rows] };
      next.tts[0] = {
        provider: LOCAL_TTS_PROVIDER,
        model: local.default_model,
        voice,
      };
      return next;
    });
  }, [mode, loaded, catalogBySlug, language]);

  function addFallback(role: ProviderRole) {
    setRoutes((current) => ({
      ...current,
      [role]: [...current[role], emptyRow()],
    }));
  }

  function removeRow(role: ProviderRole, index: number) {
    const row = routes[role][index];
    if (role === "tts" && row?.provider === LOCAL_TTS_PROVIDER) {
      dismissedLocal.current = true;
    }
    setRoutes((current) => ({
      ...current,
      [role]: current[role].filter((_, position) => position !== index),
    }));
  }

  function moveRow(role: ProviderRole, index: number, delta: number) {
    setRoutes((current) => {
      const list = [...current[role]];
      const target = index + delta;
      if (target < 0 || target >= list.length) return current;
      const [item] = list.splice(index, 1);
      list.splice(target, 0, item);
      return { ...current, [role]: list };
    });
  }

  async function testRoute(provider: string, role: ProviderRole) {
    setTesting(`${role}:${provider}`);
    try {
      const result = await apiFetch<ProviderTestResult>(
        `/me/providers/${provider}/test?task=${role}&language=${encodeURIComponent(language)}`,
        { method: "POST" },
      );
      if (result.audio_base64) {
        const audio = new Audio(
          `data:${result.content_type ?? "audio/wav"};base64,${result.audio_base64}`,
        );
        void audio.play().catch(() => undefined);
      }
      if (result.image_base64) {
        const type = result.image_content_type ?? "image/png";
        setPreviewImage((current) => ({
          ...current,
          [`${role}:${provider}`]: `data:${type};base64,${result.image_base64}`,
        }));
      }
    } catch {
      // O painel do provedor mostra o detalhe do erro.
    } finally {
      setTesting("");
    }
  }

  const firstOccurrence = useMemo(() => {
    const map: Record<string, string> = {};
    ROLES.forEach((role) => {
      routes[role].forEach((row, index) => {
        if (!row.provider) return;
        if (!(row.provider in map)) map[row.provider] = `${role}-${index}`;
      });
    });
    return map;
  }, [routes]);

  if (!loaded) {
    return <p className="text-sm text-body">{t("common.loading")}</p>;
  }

  return (
    <div className="space-y-4">
      {ROLES.map((role) => {
        const capability = ROLE_CAPABILITY[role];
        const rows = routes[role];
        return (
          <section key={role} className="card p-5">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div>
                <h3 className="font-semibold text-ink">
                  {t(`providers.roles.${role}.title` as TranslationKey)}
                </h3>
                <p className="mt-1 text-xs text-body">
                  {t(`providers.roles.${role}.description` as TranslationKey)}
                </p>
              </div>
              <span className="rounded-pill bg-mist px-3 py-1 text-[11px] font-medium text-body">
                {ROLE_REQUIRED[role]
                  ? t("providers.roleRequired")
                  : t("providers.roleOptional")}
              </span>
            </div>

            {role === "image" && (
              <p className="mt-3 rounded-xl bg-tangerine-soft px-4 py-3 text-xs text-ink">
                {t("providers.imageCost")}
              </p>
            )}

            <div className="mt-4 space-y-3">
              {rows.length === 0 && (
                <p className="text-xs text-body">{t("providers.roleEmpty")}</p>
              )}
              {rows.map((row, index) => {
                const item = row.provider ? catalogBySlug[row.provider] : undefined;
                const isLocal = item?.kind === "local_tts";
                const disabledReasons: Record<string, string> = {};
                catalog.forEach((candidate) => {
                  if (candidate.kind === "local_tts" && !localAvailable) {
                    disabledReasons[candidate.slug] = t("providers.localUnavailable");
                  } else if (!candidate.capabilities.includes(capability)) {
                    disabledReasons[candidate.slug] = t("providers.unsupported");
                  } else if (!coversLanguage(candidate, role, language)) {
                    disabledReasons[candidate.slug] = t("providers.languageUnsupported");
                  }
                });
                const credential = row.provider
                  ? credentialBySlug[row.provider]
                  : undefined;
                const showToken =
                  Boolean(item?.needs_key) &&
                  firstOccurrence[row.provider] === `${role}-${index}`;
                const tokenValue = keys[row.provider] ?? "";
                const voices = voicesFor(item, language);

                return (
                  <div
                    key={`${role}-${index}`}
                    className="rounded-2xl border border-line bg-mist/40 p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="text-xs font-semibold text-body">
                        {index === 0
                          ? t("providers.primary")
                          : t("providers.fallback", { number: index })}
                      </p>
                      <div className="flex items-center gap-1">
                        <button
                          type="button"
                          onClick={() => moveRow(role, index, -1)}
                          disabled={index === 0}
                          aria-label={t("providers.moveUp")}
                          className="rounded-pill border border-line bg-white px-2 py-1 text-[11px] text-body disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                        >
                          ↑
                        </button>
                        <button
                          type="button"
                          onClick={() => moveRow(role, index, 1)}
                          disabled={index === rows.length - 1}
                          aria-label={t("providers.moveDown")}
                          className="rounded-pill border border-line bg-white px-2 py-1 text-[11px] text-body disabled:opacity-40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                        >
                          ↓
                        </button>
                        {rows.length > 1 || !ROLE_REQUIRED[role] ? (
                          <button
                            type="button"
                            onClick={() => removeRow(role, index)}
                            aria-label={t("providers.removeFallback")}
                            className="rounded-pill border border-line bg-white px-2 py-1 text-[11px] text-body focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                          >
                            ✕
                          </button>
                        ) : null}
                      </div>
                    </div>

                    <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
                      <div>
                        <label
                          htmlFor={`provider-${role}-${index}`}
                          className="text-xs font-medium text-ink"
                        >
                          {t("providers.providerLabel")}
                        </label>
                        <ProviderSelect
                          id={`provider-${role}-${index}`}
                          value={row.provider}
                          options={catalog}
                          disabledReasons={disabledReasons}
                          onChange={(slug) => selectProvider(role, index, slug)}
                          placeholder={t("providers.selectProvider")}
                          label={t("providers.providerLabel")}
                          locale={locale}
                        />
                      </div>

                      {!isLocal && (
                        <div>
                          <label
                            htmlFor={`model-${role}-${index}`}
                            className="text-xs font-medium text-ink"
                          >
                            {t("providers.model")}
                          </label>
                          <input
                            id={`model-${role}-${index}`}
                            maxLength={120}
                            value={row.model}
                            placeholder={
                              item?.role_models?.[role] ??
                              item?.default_model ??
                              t("providers.modelPlaceholder")
                            }
                            onChange={(event) =>
                              updateRow(role, index, { model: event.target.value })
                            }
                            className="mt-1.5 w-full rounded-xl border border-line bg-white px-3 py-2.5 text-sm text-ink placeholder:text-body/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                          />
                        </div>
                      )}

                      {isLocal && (
                        <div>
                          <p className="text-xs font-medium text-ink">
                            {t("providers.localEngine")}
                          </p>
                          <p className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-body">
                            <span className="rounded-pill bg-emerald-50 px-2 py-0.5 text-[11px] font-medium text-emerald-700">
                              {t("providers.localBadge")}
                            </span>
                            <span>{row.model || item?.default_model}</span>
                          </p>
                        </div>
                      )}

                      {role === "tts" && (
                        <div>
                          <label
                            htmlFor={`voice-${role}-${index}`}
                            className="text-xs font-medium text-ink"
                          >
                            {t("providers.voiceLabel")}
                          </label>
                          <select
                            id={`voice-${role}-${index}`}
                            value={row.voice ?? ""}
                            onChange={(event) =>
                              updateRow(role, index, { voice: event.target.value || null })
                            }
                            className="mt-1.5 w-full rounded-xl border border-line bg-white px-3 py-2.5 text-sm text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                          >
                            <option value="">{t("providers.voicePlaceholder")}</option>
                            {voices.map((voice) => (
                              <option key={voice.id} value={voice.id}>
                                {voice.label}
                              </option>
                            ))}
                          </select>
                        </div>
                      )}

                      {showToken && (
                        <div>
                          <label
                            htmlFor={`token-${role}-${index}`}
                            className="text-xs font-medium text-ink"
                          >
                            {t("providers.key")}
                          </label>
                          <input
                            id={`token-${role}-${index}`}
                            type="password"
                            autoComplete="off"
                            maxLength={512}
                            value={tokenValue}
                            placeholder={t("providers.keyPlaceholder")}
                            onChange={(event) =>
                              setKeys((current) => ({
                                ...current,
                                [row.provider]: event.target.value,
                              }))
                            }
                            className="mt-1.5 w-full rounded-xl border border-line bg-white px-3 py-2.5 text-sm text-ink placeholder:text-body/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                          />
                          <p className="mt-1 text-[11px] text-body">
                            {credential
                              ? t("providers.keyAlready")
                              : t("providers.keyHelp")}
                          </p>
                        </div>
                      )}
                    </div>

                    {row.provider && item && !coversLanguage(item, role, language) && (
                      <p className="mt-2 text-[11px] text-red-700">
                        {t("providers.languageUnsupported")}
                      </p>
                    )}

                    {mode === "manage" && row.provider && (
                      <div className="mt-3 flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() => void testRoute(row.provider, role)}
                          disabled={testing === `${role}:${row.provider}`}
                          className="rounded-pill border border-line bg-white px-3 py-1 text-[11px] font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:opacity-50"
                        >
                          {testing === `${role}:${row.provider}`
                            ? t("providers.testing")
                            : t("providers.test")}
                        </button>
                        {item?.key_url && (
                          <a
                            href={item.key_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[11px] font-medium text-tangerine-dark underline"
                          >
                            {t("providers.getKey")}
                          </a>
                        )}
                      </div>
                    )}

                    {role === "image" && previewImage[`${role}:${row.provider}`] && (
                      <figure className="mt-3">
                        <img
                          src={previewImage[`${role}:${row.provider}`]}
                          alt={t("providers.imagePreviewAlt")}
                          width={160}
                          height={160}
                          className="rounded-2xl border border-line bg-white object-cover"
                        />
                        <figcaption className="mt-1 text-[11px] text-body">
                          {t("providers.imagePreview")}
                        </figcaption>
                      </figure>
                    )}
                  </div>
                );
              })}
            </div>

            <button
              type="button"
              onClick={() => addFallback(role)}
              className="mt-3 rounded-pill border border-line bg-white px-4 py-1.5 text-xs font-medium text-body transition hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {rows.length === 0
                ? `+ ${t("providers.addProvider")}`
                : `+ ${t("providers.addFallback")}`}
            </button>
          </section>
        );
      })}
    </div>
  );
}

function fromServer(
  routes: Record<string, ProviderRoute[]> | undefined,
): Record<ProviderRole, RouteDraft[]> {
  const result = emptyRoutes();
  if (!routes) return result;
  (Object.keys(result) as ProviderRole[]).forEach((role) => {
    const list = routes[role] ?? [];
    result[role] = list.length
      ? list.map((route) => ({
          provider: route.provider,
          model: route.model,
          voice: route.voice,
        }))
      : role === "text"
        ? [emptyRow()]
        : [];
  });
  return result;
}
