/** Cliente da API: mesma origem (/api/*), cookies httpOnly e refresh automático. */

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export interface User {
  id: string;
  email: string;
  name: string;
  role: "owner" | "member";
  ui_language: string;
  target_language: string | null;
  study_languages: string[];
  level: string | null;
  level_band: string | null;
  program_source: string | null;
  program_topics: string[];
  onboarding_completed: boolean;
  settings: Record<string, unknown>;
  created_at: string;
}

export interface OnboardingResult extends User {
  exercise_mode: "monolingual" | "bilingual";
  program_ids: string[];
  active_program_id: string | null;
}

export interface UserLanguage {
  code: string;
  enabled: boolean;
  active: boolean;
  level: string | null;
  program_status: string | null;
}

export interface UserLanguages {
  languages: UserLanguage[];
  target_language: string | null;
  default_level: string | null;
}

export type ProgramMode = "standard" | "curriculum";

export interface OutlineUnit {
  slug: string;
  title: string;
  goal: string;
  source_ref?: string | null;
}

export interface CurriculumOutline {
  title: string;
  language: string | null;
  summary: string;
  themes: string[];
  units: OutlineUnit[];
  warnings: string[];
}

export interface CurriculumImportResult {
  document_id: string;
  source_type: "file" | "text" | "url";
  title: string | null;
  filename: string | null;
  source_url: string | null;
  extracted_chars: number;
  preview: string;
  outline: CurriculumOutline;
  outline_source: "llm" | "heuristic";
  warnings: string[];
  created_at: string;
}

export interface CurriculumListItem {
  document_id: string;
  source_type: "file" | "text" | "url";
  title: string | null;
  filename: string | null;
  extracted_chars: number;
  created_at: string;
}

export interface ProgramJob {
  id: string;
  status: string;
  stage: string | null;
  current_label: string | null;
  done_lessons: number;
  total_lessons: number;
  done_exercises: number;
  total_exercises: number;
  attempts: number;
  error: string | null;
  /** Provedor/modelo que responderam a última lição gerada. */
  last_provider: string | null;
  last_model: string | null;
  heartbeat_at: string | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface ProgramProvider {
  provider: string;
  model: string;
}

export interface ProgramTotals {
  units: number;
  lessons: number;
  exercises: number;
}

export interface LearningProgram {
  id: string;
  target_language: string;
  level: string;
  mode: ProgramMode;
  status: string;
  is_active: boolean;
  curriculum_document_id: string | null;
  totals: ProgramTotals;
  generated: ProgramTotals;
  percent: number;
  error: string | null;
  job: ProgramJob | null;
  /** Principal + fallbacks de texto, na ordem em que serão tentados. */
  provider_chain: ProgramProvider[];
  created_at: string;
  finished_at: string | null;
}

export interface InvitePreview {
  email: string;
  role: string;
  expires_at: string;
}

/** Nenhum destes tipos contém a chave cadastrada — só `key_hint`. */
export interface ProviderVoice {
  id: string;
  label: string;
  language: string;
  gender: "female" | "male" | "neutral";
}

export interface ProviderCatalogItem {
  slug: string;
  label: string;
  capabilities: string[];
  needs_key: boolean;
  cloud: boolean;
  default_model: string;
  key_url: string;
  kind: "http" | "local_tts";
  api_style: "openai" | "anthropic";
  tts_languages: string[] | null;
  stt_languages: string[] | null;
  /** Modelo sugerido por papel (ex.: `image` → `gpt-image-1`). */
  role_models: Record<string, string>;
  voices: ProviderVoice[];
}

export type ProviderRole = "text" | "stt" | "tts" | "image";

export interface ProviderRoute {
  provider: string;
  label: string;
  model: string;
  voice: string | null;
}

export interface ModelRouteInput {
  provider: string;
  model: string;
  voice?: string | null;
}

export interface ModelRoutesPayload {
  routes: Record<string, ModelRouteInput[]>;
}

export interface ProviderKeyInput {
  provider: string;
  api_key?: string;
}

export interface ProviderCredential {
  id: string;
  provider: string;
  label: string;
  key_hint: string | null;
  base_url: string;
  model: string;
  capabilities: string[];
  is_active: boolean;
  last_tested_at: string | null;
  last_used_at: string | null;
  last_error: string | null;
  created_at: string;
}

export interface ProviderList {
  items: ProviderCredential[];
  catalog: ProviderCatalogItem[];
  fallback_order: string[];
  offline_mode: boolean;
  routes: Record<string, ProviderRoute[]>;
  /** O motor de voz local só funciona se o modelo estiver instalado no servidor. */
  local_tts_available: boolean;
}

export interface ProviderTestResult {
  provider: string;
  ok: boolean;
  status: "ok" | "invalid_key" | "quota" | "provider_error" | "network";
  message: string;
  latency_ms: number | null;
  /** Áudio do teste de voz (base64), quando o papel é `tts`. */
  audio_base64?: string | null;
  content_type?: string | null;
  /** Imagem do teste de imagem (base64), quando o papel é `image`. */
  image_base64?: string | null;
  image_content_type?: string | null;
}

export type LessonStatus = "locked" | "available" | "completed";

export interface CurriculumItem {
  id: string;
  kind: string;
  front_text: string;
  example: string | null;
  gloss: string;
  gloss_locale: string;
}

export interface CurriculumExercise {
  id: string;
  type: string;
  skill?: string | null;
  /** Item de vocabulário do exercício (quando houver). */
  item_id?: string | null;
  prompt: string;
  answer: string;
  options: string[] | null;
  payload?: Record<string, unknown> | null;
  audio_text?: string | null;
  explanation?: string | null;
  source_ref?: string | null;
  order_index: number;
  /** Caminho da imagem do exercício de imagem (estática ou gerada). */
  image_url?: string | null;
  /** `false` quando não há imagem possível — o exercício é omitido. */
  image_available?: boolean;
}

export interface CurriculumLesson {
  id: string;
  slug: string;
  title: string;
  order_index: number;
  kind: string;
  xp_reward: number;
  status: LessonStatus;
  exercise_count: number;
  /** Maestria (0–3) e acerto em %, calculados pelas tentativas. */
  stars?: number;
  accuracy?: number | null;
}

export interface CurriculumLessonDetail extends CurriculumLesson {
  /** Idioma estudado da unidade (o que a voz do player fala). */
  target_language: string;
  items: CurriculumItem[];
  exercises: CurriculumExercise[];
}

export interface CurriculumUnit {
  id: string;
  target_language: string;
  level: string;
  slug: string;
  title: string;
  description: string | null;
  order_index: number;
  status: LessonStatus;
  lessons: CurriculumLesson[];
  items?: CurriculumItem[];
}

export interface Curriculum {
  target_language: string;
  level: string | null;
  locale: string;
  units: CurriculumUnit[];
}

export interface DeckCard {
  id: string;
  front_text: string;
  back_text: string;
  example: string | null;
}

export interface Deck {
  id: string;
  slug: string;
  title: string;
  description: string | null;
  level: string;
  item_count: number;
  /** Baralho oficial do currículo ou próprio do usuário. */
  official?: boolean;
  items?: CurriculumItem[];
  cards?: DeckCard[];
}

export interface Certificate {
  id: string;
  language: string;
  level: string;
  code: string;
  issued_at: string;
}

export interface CertificateList {
  earned: Certificate[];
  available: { language: string; level: string }[];
}

export interface CertificateVerification {
  valid: boolean;
  holder?: string | null;
  language?: string | null;
  level?: string | null;
  issued_at?: string | null;
}

export interface ErrorNote {
  id: string;
  exercise_id: string;
  lesson_id: string;
  lesson_title: string;
  unit_title: string;
  skill: string | null;
  exercise_type: string;
  prompt: string;
  answer: string;
  last_answer: string | null;
  wrong_count: number;
  resolved: boolean;
  updated_at: string;
}

export interface ErrorList {
  notes: ErrorNote[];
  open_count: number;
}

export interface SkillProgress {
  skill: string;
  attempts: number;
  correct: number;
  accuracy: number;
  avg_seconds: number;
}

export interface ProgressSummary {
  total_attempts: number;
  accuracy: number;
  total_seconds: number;
  skills: SkillProgress[];
}

export interface PlacementQuestion {
  exercise_id: string;
  level: string;
  type: string;
  prompt: string;
  options: string[];
}

export interface PlacementResult {
  level: string;
  applied: boolean;
  correct: number;
  total: number;
  by_level: Record<string, number>;
}

export interface RoleplayScenario {
  slug: string;
  level: string;
  title_key: string;
  description_key: string;
}

export interface AppNotification {
  id: string;
  kind: string;
  data: Record<string, unknown>;
  read: boolean;
  created_at: string;
}

export interface NotificationList {
  unread: number;
  items: AppNotification[];
  push: {
    subscribed: boolean;
    reminder_enabled: boolean;
  };
}

export interface ContentSummary {
  languages: {
    target_language: string;
    units: number;
    lessons: number;
    items: number;
    exercises: number;
  }[];
}

export interface DeckImportResult {
  imported: number;
  skipped: number;
  deck: Deck;
}

export interface DeckList {
  target_language: string;
  decks: Deck[];
}

export interface CompleteResult {
  lesson_id: string;
  status: "completed" | "already_completed";
  xp_earned: number;
  completed_at: string;
}

export interface TutorChatResult {
  ok: boolean;
  content: string;
  provider: string | null;
  model: string | null;
  status: string;
  message: string;
  tried: string[];
}

export interface CorrectionItem {
  wrong: string;
  right: string;
  why: string;
}

export interface TutorCorrectionResult {
  ok: boolean;
  correct: boolean;
  feedback: string;
  /** 0–100; em texto aberto é a qualidade geral. */
  score: number;
  summary: string;
  items: CorrectionItem[];
  corrected_text: string | null;
  provider: string | null;
  model: string | null;
  status: string;
  message: string;
  tried: string[];
}

export interface DeckReviewResult {
  ok: boolean;
  item_id: string | null;
  card_id?: string | null;
  xp_earned: number;
  cards_today: number;
  cards_streak_max: number;
  daily_xp: number;
  daily_goal: number;
  streak: number;
  due_date: string;
}

export interface TutorTtsResult {
  ok: boolean;
  audio_base64: string | null;
  content_type: string | null;
  provider: string | null;
  model: string | null;
  status: string;
  message: string;
  tried: string[];
}

export interface TutorSttResult {
  ok: boolean;
  text: string;
  provider: string | null;
  model: string | null;
  status: string;
  message: string;
  tried: string[];
}

/** Situação de uma palavra na comparação da pronúncia. */
export type WordScoreStatus = "ok" | "close" | "wrong" | "missing" | "extra";

export interface WordScore {
  expected: string | null;
  heard: string | null;
  status: WordScoreStatus;
  /** 0–100 de semelhança com a palavra esperada. */
  score?: number;
  /** Sílabas da palavra esperada (dica de pronúncia). */
  syllables?: string[];
  /** Fonemas IPA da palavra, quando o idioma é suportado. */
  ipa?: string | null;
}

export interface PronunciationScore {
  ok: boolean;
  score: number;
  passed: boolean;
  threshold: number;
  ipa_expected?: string | null;
  ipa_transcript?: string | null;
  words: WordScore[];
}

export interface TextScore {
  ok: boolean;
  correct: boolean;
  expected_normalized: string;
  answer_normalized: string;
}

export interface AttemptResult {
  ok: boolean;
  attempt_id: string;
  /** Veredito do servidor; o cliente não decide mais se acertou. */
  correct: boolean | null;
  score: number | null;
  expected: string;
  feedback: string;
  corrected_answer: string | null;
  items: CorrectionItem[];
  graded_by: "deterministic" | "llm" | "fallback" | "client_legacy";
  cached: boolean;
  degraded: boolean;
  xp_earned: number;
  missions_updated: number;
  lesson_completed: boolean;
  lesson_xp: number;
  daily_xp: number;
  daily_goal: number;
  streak: number;
  replay: boolean;
}

export interface SessionUnit {
  id: string;
  title: string;
  level: string;
  number: number;
}

export interface ReviewLesson {
  id: string;
  title: string;
  unit_title: string;
  stars: number;
  accuracy: number | null;
}

export interface SkillSession {
  lesson: CurriculumLesson;
  unit: SessionUnit;
  target_language: string;
  skill: string;
  position: number;
  total: number;
  completed?: boolean;
  skill_missing?: boolean;
  skill_done?: boolean;
  lesson_done?: number;
  lesson_total?: number;
  replay?: boolean;
  lesson_number?: number;
  lesson_count?: number;
  next_unit_title?: string | null;
  review_lessons?: ReviewLesson[];
  items: CurriculumItem[];
  exercises: CurriculumExercise[];
}

export type MissionType =
  | "complete_lesson"
  | "review_flashcards"
  | "practice_speaking"
  | "practice_listening"
  | "practice_writing"
  | "use_tutor"
  | "maintain_streak"
  | "cards_streak"
  | "speaking_ok"
  | "write_words";

export interface DashboardMission {
  id: string;
  type: MissionType;
  target: number;
  progress: number;
  completed: boolean;
  xp_reward: number;
}

export interface DashboardBadge {
  slug: string;
  earned: boolean;
  earned_at: string | null;
}

export interface DashboardLeagueEntry {
  user_id: string;
  name: string;
  xp: number;
  rank: number;
  me: boolean;
}

export interface DashboardSkill {
  skill: string;
  total: number;
  done: number;
}

export interface DashboardLesson {
  id: string;
  title: string;
  status: "completed" | "current" | "locked";
  exercise_total: number;
  exercise_done: number;
  stars: number;
  accuracy: number | null;
  skills?: DashboardSkill[];
}

export interface Dashboard {
  user_name: string;
  ui_language: string;
  target_language: string | null;
  study_languages: string[];
  streak: { current: number; longest: number };
  xp: {
    today: number;
    goal: number;
    week_total: number;
    week: Array<{ day: string; xp: number }>;
  };
  unit: { id: string; title: string; level: string; number: number } | null;
  lessons: DashboardLesson[];
  next_lesson: { lesson_id: string | null; skill: string | null };
  missions: DashboardMission[];
  badges: DashboardBadge[];
  league: {
    tier: "bronze" | "silver" | "gold" | "diamond";
    rank: number | null;
    season: number;
    season_week: number;
    promotion_slots: number;
    entries: DashboardLeagueEntry[];
  };
}
// O refresh token é rotacionado: duas respostas 401 simultâneas precisam
// compartilhar a mesma renovação, senão a segunda tenta usar um token já
// revogado pela primeira e derruba uma das telas sem necessidade.
let refreshPromise: Promise<boolean> | null = null;

function refreshSession(): Promise<boolean> {
  if (!refreshPromise) {
    refreshPromise = fetch("/api/auth/refresh", {
      method: "POST",
      credentials: "same-origin",
    })
      .then((response) => response.ok)
      .catch(() => false)
      .finally(() => {
        refreshPromise = null;
      });
  }
  return refreshPromise;
}

async function errorDetail(response: Response): Promise<string> {
  let detail = "Erro na requisição.";
  try {
    const body: unknown = await response.json();
    if (body && typeof body === "object" && "detail" in body) {
      const raw = body.detail;
      if (typeof raw === "string") {
        detail = raw;
      } else if (Array.isArray(raw) && raw.length > 0) {
        // FastAPI devolve lista de erros de validação (422).
        const first = raw[0] as { msg?: unknown; loc?: unknown };
        const message = typeof first.msg === "string" ? first.msg : "";
        const field = Array.isArray(first.loc)
          ? first.loc.filter((part) => part !== "body").join(".")
          : "";
        detail = field ? `${field}: ${message}` : message || detail;
      }
    }
  } catch {
    // Resposta sem JSON: mantém a mensagem genérica.
  }
  return detail;
}

function prepareHeaders(init: RequestInit): Headers {
  const headers = new Headers(init.headers);
  if (
    init.body !== undefined &&
    !(init.body instanceof FormData) &&
    !headers.has("Content-Type")
  ) {
    headers.set("Content-Type", "application/json");
  }
  return headers;
}

export async function apiFetch<T>(
  path: string,
  init: RequestInit = {},
  allowRefresh = true,
): Promise<T> {
  const response = await apiStream(path, init, allowRefresh);
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

/**
 * Faz a requisição e devolve a `Response` crua (para SSE/streaming), com o
 * mesmo refresh automático de sessão do `apiFetch`.
 */
export async function apiStream(
  path: string,
  init: RequestInit = {},
  allowRefresh = true,
): Promise<Response> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: prepareHeaders(init),
    credentials: "same-origin",
  });

  if (response.status === 401 && allowRefresh && !path.startsWith("/auth/")) {
    if (await refreshSession()) return apiStream(path, init, false);
  }

  if (!response.ok) {
    throw new ApiError(response.status, await errorDetail(response));
  }

  return response;
}

export function jsonBody(value: unknown): string {
  return JSON.stringify(value);
}

// ── Entrevistas com IA e currículo profissional (CV) ───────────────────────

export interface InterviewStage {
  stage: number;
  key: string;
  unlocked: boolean;
  available: boolean;
  requires_cv?: boolean;
}

export interface InterviewMeta {
  target_language: string;
  ui_language: string;
  level: string | null;
  learned_items: number;
  learned_sample: string[];
  completed_lessons: number;
  stages: InterviewStage[];
  xp_reward: number;
  next_stage_hint: { stage: number; items_needed: number } | null;
  active_resume_id: string | null;
  storage_used_bytes: number;
  storage_limit_bytes: number;
  recording_count: number;
  server_used_bytes: number | null;
  server_limit_bytes: number | null;
}

export interface InterviewRecording {
  id: string;
  session_id: string;
  status: "uploading" | "ready" | "failed";
  content_type: string;
  size_bytes: number;
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  created_at: string;
  updated_at: string;
}

export interface InterviewRecordingCreated extends InterviewRecording {
  chunk_size: number;
  uploaded_bytes: number;
}

export interface InterviewRecordingItem {
  id: string;
  session_id: string;
  target_language: string;
  stage: number;
  stage_key: string;
  session_status: string;
  score: number | null;
  content_type: string;
  size_bytes: number;
  duration_ms: number | null;
  width: number | null;
  height: number | null;
  created_at: string;
  started_at: string;
  ended_at: string | null;
}

export interface InterviewAudio {
  audio_base64: string | null;
  content_type: string | null;
}

export interface InterviewTurn {
  id: string;
  seq: number;
  role: "interviewer" | "candidate";
  text: string;
  translation: string | null;
  duration_ms: number | null;
}

export interface InterviewReportDimension {
  key: string;
  score: number;
  max: number;
  measured?: boolean;
}

export interface InterviewReport {
  score: number;
  pass_score: number;
  stage: number;
  script_key: string;
  turns: number;
  matched_prompts: number;
  prompts: number;
  matched_answers: number;
  words: number;
  wpm: number | null;
  used_phrases: string[];
  phrases: { text: string; used: boolean }[];
  dimensions: InterviewReportDimension[];
}

export interface InterviewSession {
  id: string;
  target_language: string;
  ui_language: string;
  stage: number;
  stage_key: string;
  mode: string;
  status: "active" | "completed" | "abandoned";
  score: number | null;
  report: InterviewReport | null;
  xp_awarded: number;
  turns: InterviewTurn[];
  question_count: number | null;
  recording: InterviewRecording | null;
  started_at: string;
  ended_at: string | null;
  duration_ms: number | null;
}

export interface InterviewSummary {
  id: string;
  target_language: string;
  stage: number;
  stage_key: string;
  status: "active" | "completed" | "abandoned";
  score: number | null;
  turns: number;
  has_recording: boolean;
  recording_size_bytes: number | null;
  started_at: string;
  ended_at: string | null;
  duration_ms: number | null;
  xp_awarded: number;
}

export interface InterviewStartResult {
  session: InterviewSession;
  reply: InterviewTurn;
  audio: InterviewAudio;
  tts_ok: boolean;
}

export interface InterviewTurnResult {
  ok: boolean;
  transcript: string;
  matched: boolean;
  action: "ask" | "retry" | "end";
  reply: InterviewTurn;
  audio: InterviewAudio;
  tts_ok: boolean;
  session: InterviewSession;
}

export interface ResumeExperience {
  company: string;
  role: string;
  period: string;
  highlights: string[];
}

export interface ResumeEducation {
  institution: string;
  degree: string;
  period: string;
}

export interface ResumeProfile {
  headline: string;
  summary: string;
  skills: string[];
  experiences: ResumeExperience[];
  education: ResumeEducation[];
  languages: string[];
  projects: string[];
  certifications: string[];
}

export interface ResumeItem {
  id: string;
  title: string;
  language: string | null;
  source: "upload" | "text";
  original_filename: string | null;
  size_bytes: number | null;
  raw_text: string;
  profile: ResumeProfile;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}
