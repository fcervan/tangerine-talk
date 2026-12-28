"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { useI18n } from "@/components/LocaleProvider";
import Mascot from "@/components/Mascot";
import {
  CheckIcon,
  ClockIcon,
  LockIcon,
  MicIcon,
  RotateIcon,
  SparkleIcon,
  SpeakerIcon,
} from "@/components/icons";
import { useRecorder } from "@/components/lesson/useRecorder";
import {
  ApiError,
  apiFetch,
  apiStream,
  jsonBody,
  type InterviewAudio,
  type InterviewMeta,
  type InterviewRecording,
  type InterviewRecordingCreated,
  type InterviewRecordingItem,
  type InterviewSession,
  type InterviewStartResult,
  type InterviewSummary,
  type InterviewTurn,
  type InterviewTurnResult,
  type ResumeItem,
} from "@/lib/api";
import type { TranslationKey } from "@/lib/i18n";
import { readSse } from "@/lib/sse";

import { useInterviewMedia, type RecordedVideo } from "./useInterviewMedia";

/** Total de falas do entrevistador em cada roteiro guiado. */
const SCRIPT_TURNS: Record<number, number> = { 0: 4, 1: 5 };

const STAGE_TITLE: Record<number, TranslationKey> = {
  0: "interviews.stage0",
  1: "interviews.stage1",
  2: "interviews.stage2",
  3: "interviews.stage3",
  4: "interviews.stage4",
};

const STAGE_DESC: Record<number, TranslationKey> = {
  0: "interviews.stage0Desc",
  1: "interviews.stage1Desc",
  2: "interviews.stage2Desc",
  3: "interviews.stage3Desc",
  4: "interviews.stage4Desc",
};

type View = "lobby" | "call" | "report";
type UploadState = "idle" | "uploading" | "error";
type Tab = "practice" | "videos";
type CleanupState = "idle" | "running" | "done" | "error";

function formatDate(value: string, locale: string): string {
  try {
    return new Intl.DateTimeFormat(locale, {
      day: "2-digit",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(value));
  } catch {
    return value;
  }
}

function formatDuration(value: number | null): string | null {
  if (value === null || value <= 0) return null;
  const total = Math.round(value / 1000);
  const minutes = Math.floor(total / 60);
  const seconds = total % 60;
  return `${minutes}:${String(seconds).padStart(2, "0")}`;
}

function formatBytes(value: number, locale: string): string {
  const units = ["B", "KB", "MB", "GB"];
  let size = Math.max(0, value);
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  try {
    const formatted = new Intl.NumberFormat(locale, {
      maximumFractionDigits: unit === 0 ? 0 : 1,
    }).format(size);
    return `${formatted} ${units[unit]}`;
  } catch {
    return `${Math.round(size)} ${units[unit]}`;
  }
}

export default function InterviewCenter() {
  const { t, locale } = useI18n();
  const [meta, setMeta] = useState<InterviewMeta | null>(null);
  const [history, setHistory] = useState<InterviewSummary[]>([]);
  const [resumes, setResumes] = useState<ResumeItem[]>([]);
  const [view, setView] = useState<View>("lobby");
  const [tab, setTab] = useState<Tab>("practice");
  const [videos, setVideos] = useState<InterviewRecordingItem[]>([]);
  const [videosLoading, setVideosLoading] = useState(false);
  const [videosError, setVideosError] = useState(false);
  const [expandedVideo, setExpandedVideo] = useState<string | null>(null);
  const [cleanupState, setCleanupState] = useState<CleanupState>("idle");
  const [cleanupMessage, setCleanupMessage] = useState<string | null>(null);
  const [session, setSession] = useState<InterviewSession | null>(null);
  const [currentLine, setCurrentLine] = useState<InterviewTurn | null>(null);
  const [audio, setAudio] = useState<InterviewAudio | null>(null);
  const [startingStage, setStartingStage] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [jobDescription, setJobDescription] = useState("");

  const [wantVideo, setWantVideo] = useState(true);
  const [handsFree, setHandsFree] = useState(false);
  const [showHint, setShowHint] = useState(false);
  const [typing, setTyping] = useState(false);
  const [typed, setTyped] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<"ok" | "retry" | null>(null);
  const [candidateSaid, setCandidateSaid] = useState("");
  const [interrupted, setInterrupted] = useState(false);
  const [confirmEnd, setConfirmEnd] = useState(false);
  const startedAtRef = useRef<number>(0);
  const submittedRef = useRef(false);
  const mediaActiveRef = useRef(false);
  const finalizingRef = useRef(false);
  const startingListenRef = useRef(false);
  const handleBargeInRef = useRef<() => void>(() => undefined);
  const streamAbortRef = useRef<AbortController | null>(null);

  const [uploadState, setUploadState] = useState<UploadState>("idle");
  const [uploadProgress, setUploadProgress] = useState(0);
  const [uploadQuota, setUploadQuota] = useState(false);
  const [pendingVideo, setPendingVideo] = useState<RecordedVideo | null>(null);

  const media = useInterviewMedia({
    bargeIn: handsFree && view === "call" && session?.status === "active" && !typing,
    onBargeIn: () => handleBargeInRef.current(),
  });

  const targetLanguage = meta?.target_language ?? "en-US";
  const recorder = useRecorder(targetLanguage, {
    mode: handsFree ? "hands-free" : "push",
  });

  // ── Carregamento inicial ────────────────────────────────────────────────
  const refreshHistory = useCallback(async () => {
    try {
      setHistory(await apiFetch<InterviewSummary[]>("/interviews"));
    } catch {
      // mantém a lista atual
    }
  }, []);

  const refreshMeta = useCallback(async () => {
    try {
      setMeta(await apiFetch<InterviewMeta>("/interviews/meta"));
    } catch {
      // mantém o estado atual
    }
  }, []);

  const refreshVideos = useCallback(async () => {
    setVideosLoading(true);
    setVideosError(false);
    try {
      setVideos(await apiFetch<InterviewRecordingItem[]>("/interviews/recordings"));
    } catch {
      setVideosError(true);
    } finally {
      setVideosLoading(false);
    }
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const [nextMeta, nextHistory, nextResumes] = await Promise.all([
        apiFetch<InterviewMeta>("/interviews/meta"),
        apiFetch<InterviewSummary[]>("/interviews"),
        apiFetch<ResumeItem[]>("/resumes"),
      ]);
      setMeta(nextMeta);
      setHistory(nextHistory);
      setResumes(nextResumes);
    } catch {
      setError(t("interviews.loadError"));
    }
  }, [t]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (tab === "videos") void refreshVideos();
  }, [refreshVideos, tab]);

  useEffect(() => {
    setHandsFree(window.localStorage.getItem("tt_speech_mode") === "hands-free");
    setWantVideo(window.localStorage.getItem("tt_interview_video") !== "0");
  }, []);

  // ── Upload em partes do vídeo gravado ───────────────────────────────────
  const uploadVideo = useCallback(
    async (sessionId: string, video: RecordedVideo) => {
      setUploadState("uploading");
      setUploadProgress(0);
      setUploadQuota(false);
      try {
        const baseType = video.mimeType.split(";")[0]?.trim().toLowerCase() || "video/webm";
        const created = await apiFetch<InterviewRecordingCreated>(
          `/interviews/${sessionId}/recording`,
          {
            method: "POST",
            body: jsonBody({
              content_type: baseType,
              size_bytes: video.blob.size,
              duration_ms: Math.round(video.durationMs),
              width: video.width,
              height: video.height,
            }),
          },
        );
        const chunkSize = created.chunk_size > 0 ? created.chunk_size : 2 * 1024 * 1024;
        let offset = 0;
        while (offset < video.blob.size) {
          const chunk = video.blob.slice(offset, Math.min(offset + chunkSize, video.blob.size));
          await apiFetch(`/interviews/${sessionId}/recording/chunk?offset=${offset}`, {
            method: "PUT",
            body: chunk,
            headers: { "Content-Type": "application/octet-stream" },
          });
          offset += chunk.size;
          setUploadProgress(Math.min(100, Math.round((offset / video.blob.size) * 100)));
        }
        const done = await apiFetch<InterviewRecording>(
          `/interviews/${sessionId}/recording/complete`,
          {
            method: "POST",
            body: jsonBody({ expected_bytes: video.blob.size }),
          },
        );
        setPendingVideo(null);
        setUploadState("idle");
        setUploadProgress(100);
        setSession((previous) =>
          previous && previous.id === sessionId ? { ...previous, recording: done } : previous,
        );
        await Promise.all([refreshHistory(), refreshMeta(), refreshVideos()]);
      } catch (err) {
        setUploadState("error");
        setUploadQuota(err instanceof ApiError && err.status === 413);
      }
    },
    [refreshHistory, refreshMeta, refreshVideos],
  );

  const finalizeVideo = useCallback(
    async (sessionId: string) => {
      if (finalizingRef.current || !mediaActiveRef.current) return;
      finalizingRef.current = true;
      mediaActiveRef.current = false;
      try {
        const video = await media.stopRecording();
        if (!video) return;
        setPendingVideo(video);
        await uploadVideo(sessionId, video);
      } finally {
        finalizingRef.current = false;
      }
    },
    [media, uploadVideo],
  );

  const stopMediaForInterview = useCallback(() => {
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    mediaActiveRef.current = false;
    media.stopSpeaking();
    media.discardRecording();
    submittedRef.current = false;
    if (recorder.state === "recording") {
      void recorder.stop().then(() => recorder.reset());
    } else {
      recorder.reset();
    }
  }, [media, recorder]);

  // ── Iniciar entrevista ──────────────────────────────────────────────────
  async function startInterview(stage: number, jobText?: string) {
    setStartingStage(stage);
    setError(null);
    setUploadState("idle");
    setUploadProgress(0);
    setUploadQuota(false);
    setPendingVideo(null);
    finalizingRef.current = false;

    let recordingStarted = false;
    if (wantVideo) {
      recordingStarted = await media.startRecording();
    }
    mediaActiveRef.current = recordingStarted;
    try {
      const result = await apiFetch<InterviewStartResult>("/interviews", {
        method: "POST",
        body: jsonBody(
          stage === 3
            ? { stage, job_description: (jobText ?? "").trim() }
            : { stage },
        ),
      });
      setSession(result.session);
      setCurrentLine(result.reply);
      setAudio(result.audio);
      setShowHint(false);
      setTyping(false);
      setTyped("");
      setFeedback(null);
      setCandidateSaid("");
      setInterrupted(false);
      setConfirmEnd(false);
      setSubmitting(false);
      setView("call");
      void media.speak(result.reply.text, result.audio, result.session.target_language);
      void refreshHistory();
    } catch (err) {
      if (mediaActiveRef.current) {
        mediaActiveRef.current = false;
        media.discardRecording();
      }
      setError(err instanceof ApiError ? err.message : t("interviews.startError"));
    } finally {
      setStartingStage(null);
    }
  }

  // ── Enviar resposta (texto ou transcrição) ──────────────────────────────
  const submitAnswer = useCallback(
    async (text: string, durationMs?: number) => {
      if (!session || submitting) return;
      const cleaned = text.trim();
      if (!cleaned) return;
      setSubmitting(true);
      setError(null);
      setInterrupted(false);
      setTyping(false);
      const payload = {
        text: cleaned,
        duration_ms: durationMs && durationMs > 0 ? Math.round(durationMs) : null,
      };
      const applyResult = (result: InterviewTurnResult, playback: Promise<void>) => {
        setSession(result.session);
        setCandidateSaid(cleaned);
        setFeedback(result.action === "retry" ? "retry" : "ok");
        setCurrentLine(result.reply);
        setAudio(null);
        setShowHint(false);
        setTyped("");
        if (result.action === "end" || result.session.status !== "active") {
          setView("report");
          void refreshHistory();
          // Inclui a fala final do entrevistador no vídeo antes de parar.
          void playback.then(() => finalizeVideo(result.session.id));
        }
      };
      let streamController: AbortController | null = null;
      let streamAccepted = false;
      try {
        streamAbortRef.current?.abort();
        const controller = new AbortController();
        streamController = controller;
        streamAbortRef.current = controller;
        const response = await apiStream(`/interviews/${session.id}/turn/stream`, {
          method: "POST",
          body: jsonBody(payload),
          signal: controller.signal,
        });
        streamAccepted = true;
        if (!response.body) throw new Error("stream sem corpo");
        const events = readSse(response.body);
        const first = await events.next();
        if (first.done || first.value.event !== "turn") throw new Error("stream sem turno");
        const turn = JSON.parse(first.value.data) as InterviewTurnResult;
        const language = turn.session.target_language;
        const audioChunks = (async function* () {
          try {
            for await (const ev of events) {
              if (ev.event === "audio") {
                const chunk = JSON.parse(ev.data) as {
                  audio_base64?: string | null;
                  content_type?: string | null;
                };
                yield {
                  audio_base64: chunk.audio_base64 ?? null,
                  content_type: chunk.content_type ?? null,
                };
              } else if (ev.event === "done") {
                return;
              }
            }
          } catch {
            // Queda no meio do stream: o que já tocou vale; o resto cai na voz do navegador.
          }
        })();
        const playback = media.speakChunks(turn.reply.text, language, audioChunks);
        applyResult(turn, playback);
      } catch {
        if (streamController?.signal.aborted) {
          // Cancelado por interrupção/saída: não é erro.
          return;
        }
        if (streamAccepted) {
          // O servidor já processou o turno; recupera o estado sem reenviar.
          try {
            const detail = await apiFetch<InterviewSession>(`/interviews/${session.id}`);
            setSession(detail);
            const lastReply =
              [...detail.turns].reverse().find((turn) => turn.role === "interviewer") ?? null;
            if (lastReply) {
              setCurrentLine(lastReply);
              const playback = media.speak(lastReply.text, null, detail.target_language);
              if (detail.status !== "active") {
                setView("report");
                void refreshHistory();
                void playback.then(() => finalizeVideo(detail.id));
              }
            }
          } catch {
            setError(t("interviews.sendError"));
          }
          return;
        }
        // Fallback para o endpoint sem streaming.
        try {
          const result = await apiFetch<InterviewTurnResult>(
            `/interviews/${session.id}/turn`,
            { method: "POST", body: jsonBody(payload) },
          );
          const playback = media.speak(
            result.reply.text,
            result.audio,
            result.session.target_language,
          );
          applyResult(result, playback);
        } catch (fallbackErr) {
          if (fallbackErr instanceof ApiError && fallbackErr.status === 409) {
            setError(fallbackErr.message);
          } else {
            setError(t("interviews.sendError"));
          }
        }
      } finally {
        if (streamAbortRef.current === streamController) streamAbortRef.current = null;
        setSubmitting(false);
      }
    },
    [finalizeVideo, media, refreshHistory, session, submitting, t],
  );

  // Quando a transcrição chega (após parar a gravação), envia como resposta.
  useEffect(() => {
    if (!submittedRef.current || !recorder.transcript) return;
    submittedRef.current = false;
    const duration = startedAtRef.current ? Date.now() - startedAtRef.current : 0;
    void submitAnswer(recorder.transcript, duration);
    recorder.reset();
  }, [recorder, submitAnswer]);

  async function beginListening(wasInterrupted = false) {
    if (!session || submitting) return;
    if (recorder.state !== "idle" || startingListenRef.current) return;
    startingListenRef.current = true;
    try {
      if (wasInterrupted) setInterrupted(true);
      setFeedback(null);
      setError(null);
      startedAtRef.current = Date.now();
      submittedRef.current = true;
      await recorder.start();
    } finally {
      startingListenRef.current = false;
    }
  }

  async function toggleRecording() {
    if (!session || submitting) return;
    if (recorder.state === "recording") {
      await recorder.stop();
      return;
    }
    if (media.speaking) return;
    await beginListening(false);
  }

  // Interrupção (barge-in) no modo contínuo: a IA para e a escuta já começa.
  useEffect(() => {
    handleBargeInRef.current = () => {
      streamAbortRef.current?.abort();
      streamAbortRef.current = null;
      if (view !== "call" || recorder.state !== "idle") return;
      void beginListening(true);
    };
  });

  // Modo contínuo (full-duplex): depois que a IA termina de falar, a escuta
  // abre sozinha; ao parar de falar (silêncio), a resposta é enviada e o ciclo
  // recomeça até o relatório.
  useEffect(() => {
    if (view !== "call" || !handsFree || !session || session.status !== "active") return;
    if (typing || submitting || confirmEnd || error) return;
    if (!currentLine || media.speaking) return;
    if (recorder.state !== "idle" || recorder.error) return;
    const timer = window.setTimeout(() => {
      if (startingListenRef.current || recorder.state !== "idle") return;
      if (media.speaking || submitting) return;
      void beginListening(false);
    }, 350);
    return () => window.clearTimeout(timer);
  }, [
    confirmEnd,
    currentLine,
    error,
    handsFree,
    media.speaking,
    recorder.error,
    recorder.state,
    session,
    submitting,
    typing,
    view,
  ]);

  function toggleTyping() {
    if (!typing && recorder.state === "recording") {
      submittedRef.current = false;
      void recorder.stop().then(() => recorder.reset());
    }
    setTyping((value) => !value);
  }

  async function repeatLine() {
    if (!session || !currentLine) return;
    if (recorder.state === "recording") {
      submittedRef.current = false;
      void recorder.stop().then(() => recorder.reset());
    }
    setInterrupted(false);
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    let nextAudio = audio;
    if (!nextAudio?.audio_base64) {
      try {
        nextAudio = await apiFetch<InterviewAudio>(`/interviews/${session.id}/repeat`, {
          method: "POST",
        });
        setAudio(nextAudio);
      } catch {
        nextAudio = null;
      }
    }
    void media.speak(currentLine.text, nextAudio, session.target_language);
  }

  async function endInterview() {
    if (!session) return;
    setConfirmEnd(false);
    setInterrupted(false);
    streamAbortRef.current?.abort();
    streamAbortRef.current = null;
    if (recorder.state === "recording") {
      submittedRef.current = false;
      void recorder.stop().then(() => recorder.reset());
    }
    media.stopSpeaking();
    try {
      const ended = await apiFetch<InterviewSession>(`/interviews/${session.id}/end`, {
        method: "POST",
      });
      setSession(ended);
      setView("report");
      void refreshHistory();
      if (ended.status === "abandoned") {
        mediaActiveRef.current = false;
        media.discardRecording();
      } else {
        void finalizeVideo(ended.id);
      }
    } catch {
      setError(t("interviews.sendError"));
    }
  }

  async function openInterview(id: string) {
    try {
      const detail = await apiFetch<InterviewSession>(`/interviews/${id}`);
      stopMediaForInterview();
      setUploadState("idle");
      setUploadProgress(0);
      setUploadQuota(false);
      setPendingVideo(null);
      if (detail.status === "active") {
        const lastInterviewer =
          [...detail.turns].reverse().find((turn) => turn.role === "interviewer") ?? null;
        let recordingStarted = false;
        if (wantVideo) recordingStarted = await media.startRecording();
        mediaActiveRef.current = recordingStarted;
        finalizingRef.current = false;
        let resumedAudio: InterviewAudio | null = null;
        if (lastInterviewer) {
          try {
            resumedAudio = await apiFetch<InterviewAudio>(
              `/interviews/${detail.id}/repeat`,
              { method: "POST" },
            );
          } catch {
            resumedAudio = null;
          }
        }
        setSession(detail);
        setCurrentLine(lastInterviewer);
        setAudio(resumedAudio);
        setFeedback(null);
        setCandidateSaid("");
        setInterrupted(false);
        setShowHint(false);
        setTyping(false);
        setTyped("");
        setConfirmEnd(false);
        setSubmitting(false);
        setView(lastInterviewer ? "call" : "report");
        if (lastInterviewer) {
          void media.speak(lastInterviewer.text, resumedAudio, detail.target_language);
        }
        return;
      }
      setSession(detail);
      setCurrentLine(null);
      setAudio(null);
      setView("report");
    } catch {
      setError(t("interviews.loadError"));
    }
  }

  async function deleteInterview(id: string) {
    if (!window.confirm(t("interviews.deleteConfirm"))) return;
    try {
      await apiFetch(`/interviews/${id}`, { method: "DELETE" });
      if (session?.id === id) {
        stopMediaForInterview();
        setSession(null);
        setView("lobby");
      }
      await Promise.all([refreshHistory(), refreshMeta(), refreshVideos()]);
    } catch {
      setError(t("interviews.loadError"));
    }
  }

  async function deleteRecordingAndInterview(id: string) {
    if (!window.confirm(t("interviews.deleteRecordingConfirm"))) return;
    try {
      await apiFetch(`/interviews/${id}/recording`, { method: "DELETE" });
      stopMediaForInterview();
      setSession(null);
      setPendingVideo(null);
      setUploadState("idle");
      setExpandedVideo(null);
      if (view !== "lobby") setView("lobby");
      await Promise.all([refreshHistory(), refreshMeta(), refreshVideos(), loadAllResumes()]);
    } catch {
      setError(t("interviews.loadError"));
    }
  }

  async function openRecordingReport(id: string) {
    try {
      const detail = await apiFetch<InterviewSession>(`/interviews/${id}`);
      stopMediaForInterview();
      setSession(detail);
      setCurrentLine(null);
      setAudio(null);
      setUploadState("idle");
      setPendingVideo(null);
      setView("report");
    } catch {
      setError(t("interviews.loadError"));
    }
  }

  async function runCleanup() {
    setCleanupState("running");
    setCleanupMessage(null);
    try {
      const result = await apiFetch<{
        stale_uploads: number;
        orphan_files: number;
        broken_recordings: number;
        freed_bytes: number;
      }>("/interviews/recordings/cleanup", { method: "POST" });
      const removed =
        result.stale_uploads + result.orphan_files + result.broken_recordings;
      setCleanupMessage(
        t("interviews.cleanupDone", {
          removed,
          freed: formatBytes(result.freed_bytes, locale),
        }),
      );
      setCleanupState("done");
      await Promise.all([refreshVideos(), refreshMeta(), refreshHistory()]);
    } catch {
      setCleanupState("error");
    }
  }

  async function loadAllResumes() {
    try {
      setResumes(await apiFetch<ResumeItem[]>("/resumes"));
    } catch {
      // mantém a lista atual
    }
  }

  function backToLobby() {
    stopMediaForInterview();
    setInterrupted(false);
    setView("lobby");
    setSession(null);
    setCurrentLine(null);
    setAudio(null);
    setFeedback(null);
    setCandidateSaid("");
    setTyping(false);
    setConfirmEnd(false);
    void loadAll();
  }

  async function retryUpload() {
    if (!session || !pendingVideo) return;
    await uploadVideo(session.id, pendingVideo);
  }

  const stageLabel = (stage: number): string =>
    STAGE_TITLE[stage] ? t(STAGE_TITLE[stage]) : t("interviews.stage0");

  const progress = useMemo(() => {
    if (!session) return null;
    const total = session.question_count ?? SCRIPT_TURNS[session.stage] ?? 4;
    const answered = session.turns.filter((turn) => turn.role === "candidate").length;
    return { current: Math.min(total, answered + 1), total };
  }, [session]);

  // ── Render ──────────────────────────────────────────────────────────────
  if (view === "call" && session && currentLine) {
    return (
      <CallView
        t={t}
        session={session}
        currentLine={currentLine}
        progress={progress}
        handsFree={handsFree}
        speaking={media.speaking}
        previewStream={media.previewStream}
        recordingNow={media.recording}
        recordingNotice={media.recordingError ? t("interviews.videoUnsupported") : null}
        recorderState={recorder.state}
        recorderError={recorder.error}
        interim={recorder.interim}
        interrupted={interrupted}
        submitting={submitting}
        feedback={feedback}
        showHint={showHint}
        typing={typing}
        typed={typed}
        candidateSaid={candidateSaid}
        confirmEnd={confirmEnd}
        usingBrowserVoice={media.usingBrowserVoice}
        error={error}
        onToggleHandsFree={() => {
          const next = !handsFree;
          setHandsFree(next);
          window.localStorage.setItem("tt_speech_mode", next ? "hands-free" : "push");
        }}
        onSpeak={toggleRecording}
        onRepeat={repeatLine}
        onToggleHint={() => setShowHint((value) => !value)}
        onToggleTyping={toggleTyping}
        onTypedChange={setTyped}
        onSendTyped={() => void submitAnswer(typed)}
        onAskEnd={() => setConfirmEnd(true)}
        onCancelEnd={() => setConfirmEnd(false)}
        onConfirmEnd={() => void endInterview()}
      />
    );
  }

  if (view === "report" && session) {
    return (
      <ReportView
        t={t}
        locale={locale}
        session={session}
        uploadState={uploadState}
        uploadProgress={uploadProgress}
        uploadQuota={uploadQuota}
        hasPendingVideo={pendingVideo !== null}
        onRetryUpload={() => void retryUpload()}
        onDiscardVideo={() => {
          setPendingVideo(null);
          setUploadState("idle");
          setUploadQuota(false);
        }}
        onDeleteRecording={() => void deleteRecordingAndInterview(session.id)}
        onRepeat={() => void startInterview(session.stage)}
        onBack={backToLobby}
      />
    );
  }

  const storagePercent =
    meta && meta.storage_limit_bytes > 0
      ? Math.min(100, Math.round((meta.storage_used_bytes / meta.storage_limit_bytes) * 100))
      : 0;

  return (
    <div>
      <p className="eyebrow mb-2">{t("interviews.eyebrow")}</p>
      <h1 className="text-[28px] font-bold leading-[1.12] tracking-tight sm:text-[36px]">
        {t("interviews.title")}
      </h1>
      <p className="mt-3 max-w-2xl text-[15px] leading-relaxed text-body">
        {t("interviews.subtitle")}
      </p>

      {error ? (
        <p
          role="alert"
          className="mt-4 rounded-2xl border border-tangerine/40 bg-tangerine-soft px-4 py-3 text-[14px] text-tangerine-darker"
        >
          {error}
        </p>
      ) : null}

      <div
        role="tablist"
        aria-label={t("interviews.eyebrow")}
        className="mt-6 inline-flex rounded-pill bg-white p-1 shadow-card"
      >
        {(
          [
            { id: "practice", label: t("interviews.tabPractice") },
            { id: "videos", label: t("interviews.tabVideos") },
          ] as const
        ).map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            onClick={() => setTab(item.id)}
            className={`rounded-pill px-4 py-1.5 text-[13px] font-semibold transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine ${
              tab === item.id
                ? "bg-tangerine text-white"
                : "text-body hover:text-tangerine-darker"
            }`}
          >
            {item.label}
          </button>
        ))}
      </div>

      {!meta ? (
        <div className="mt-8 h-40 animate-pulse rounded-[24px] bg-white" aria-hidden />
      ) : (
        <>
          <section className="mt-8" aria-labelledby="interview-stages-title">
            <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
              <h2 id="interview-stages-title" className="text-[18px] font-semibold">
                {t("interviews.yourStage")}
              </h2>
              <p className="text-[13px] text-body-light">
                {t("interviews.learned", { count: meta.learned_items })}
              </p>
            </div>

            <div className="grid gap-4 md:grid-cols-2">
              {meta.stages.map((stage) => {
                const locked = !stage.unlocked || !stage.available;
                const title = stageLabel(stage.stage);
                return (
                  <article
                    key={stage.stage}
                    className={`card flex flex-col rounded-[24px] p-5 ${
                      locked ? "opacity-70" : ""
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      {locked ? (
                        <LockIcon size={18} className="text-body-light" />
                      ) : (
                        <SparkleIcon size={18} className="text-tangerine" />
                      )}
                      <h3 className="text-[16px] font-semibold">{title}</h3>
                    </div>
                    <p className="mt-2 flex-1 text-[14px] leading-relaxed text-body">
                      {STAGE_DESC[stage.stage] ? t(STAGE_DESC[stage.stage]) : ""}
                    </p>
                    {locked ? (
                      <p className="mt-3 text-[13px] text-body-light">
                        {stage.requires_cv
                          ? t("interviews.cvLockedHint")
                          : t("interviews.lockedHint", {
                              items: meta.next_stage_hint?.items_needed ?? 15,
                            })}
                      </p>
                    ) : (
                      <p className="mt-3 flex items-center gap-1.5 text-[13px] text-body-light">
                        <ClockIcon size={15} />
                        {t("interviews.xpNote", { xp: meta.xp_reward })}
                      </p>
                    )}
                    {!locked && stage.stage >= 2 ? (
                      <p className="mt-2 text-[12px] leading-relaxed text-body-light">
                        {t("interviews.generativeNote")}
                      </p>
                    ) : null}
                    {!locked && stage.stage === 3 ? (
                      <label className="mt-3 block text-[13px] font-medium text-body">
                        {t("interviews.jobLabel")}
                        <textarea
                          value={jobDescription}
                          onChange={(event) => setJobDescription(event.target.value)}
                          placeholder={t("interviews.jobPlaceholder")}
                          rows={3}
                          maxLength={8000}
                          className="mt-1 w-full rounded-2xl border border-line px-3 py-2 text-[14px] text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                        />
                        {jobDescription.trim().length < 30 ? (
                          <span className="mt-1 block text-[12px] font-normal text-body-light">
                            {t("interviews.jobTooShort")}
                          </span>
                        ) : null}
                      </label>
                    ) : null}
                    <button
                      type="button"
                      disabled={
                        locked ||
                        startingStage !== null ||
                        (stage.stage === 3 && jobDescription.trim().length < 30)
                      }
                      onClick={() =>
                        void startInterview(
                          stage.stage,
                          stage.stage === 3 ? jobDescription : undefined,
                        )
                      }
                      className="mt-4 inline-flex items-center justify-center gap-2 rounded-pill bg-tangerine px-5 py-2.5 text-[14px] font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                    >
                      <MicIcon size={17} />
                      {startingStage === stage.stage
                        ? t("interviews.starting")
                        : locked
                          ? t("interviews.locked")
                          : t("interviews.start")}
                    </button>
                  </article>
                );
              })}
            </div>

            <div className="mt-4 rounded-2xl bg-white p-4">
              <label className="flex cursor-pointer items-start gap-3">
                <input
                  type="checkbox"
                  checked={wantVideo}
                  onChange={(event) => {
                    const next = event.target.checked;
                    setWantVideo(next);
                    window.localStorage.setItem("tt_interview_video", next ? "1" : "0");
                  }}
                  className="mt-0.5 h-4 w-4 accent-tangerine"
                />
                <span>
                  <span className="block text-[14px] font-medium">
                    {t("interviews.videoToggle")}
                  </span>
                  <span className="block text-[13px] leading-relaxed text-body">
                    {t("interviews.videoToggleHint")}
                  </span>
                </span>
              </label>
              <div className="mt-3 flex items-center justify-between gap-2 text-[13px] text-body">
                <span>{t("interviews.videoQuotaLabel")}</span>
                <span>
                  {t("interviews.videoQuota", {
                    used: formatBytes(meta.storage_used_bytes, locale),
                    limit: formatBytes(meta.storage_limit_bytes, locale),
                  })}
                </span>
              </div>
              <div className="mt-1 h-1.5 overflow-hidden rounded-pill bg-mist">
                <div
                  className="h-full rounded-pill bg-tangerine"
                  style={{ width: `${storagePercent}%` }}
                />
              </div>
            </div>

            {meta.learned_sample.length > 0 ? (
              <div className="mt-4 rounded-2xl bg-white p-4">
                <p className="text-[12px] font-semibold uppercase tracking-[0.12em] text-body-light">
                  {t("interviews.learnedSample")}
                </p>
                <div className="mt-2 flex flex-wrap gap-2">
                  {meta.learned_sample.map((phrase) => (
                    <span
                      key={phrase}
                      className="rounded-pill bg-tangerine-soft px-3 py-1 text-[13px] text-tangerine-darker"
                    >
                      {phrase}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}
          </section>
        </>
      )}

      {tab === "practice" ? (
        <>
      <section className="mt-10" aria-labelledby="interview-history-title">
        <h2 id="interview-history-title" className="text-[18px] font-semibold">
          {t("interviews.historyTitle")}
        </h2>
        {history.length === 0 ? (
          <p className="mt-3 text-[14px] text-body-light">{t("interviews.historyEmpty")}</p>
        ) : (
          <ul className="mt-3 space-y-2">
            {history.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center gap-3 rounded-2xl bg-white px-4 py-3"
              >
                <button
                  type="button"
                  onClick={() => void openInterview(item.id)}
                  className="flex min-w-0 flex-1 items-center gap-3 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-tangerine-soft text-[14px] font-bold text-tangerine-darker">
                    {item.score !== null ? item.score : "—"}
                  </span>
                  <span className="min-w-0">
                    <span className="block truncate text-[14px] font-medium">
                      {stageLabel(item.stage)} ·{" "}
                      {item.status === "completed"
                        ? t("interviews.statusCompleted")
                        : item.status === "active"
                          ? t("interviews.statusActive")
                          : t("interviews.statusAbandoned")}
                    </span>
                    <span className="block text-[12px] text-body-light">
                      {formatDate(item.started_at, locale)}
                      {item.has_recording && item.recording_size_bytes !== null
                        ? ` · ${t("interviews.hasVideo")} · ${formatBytes(
                            item.recording_size_bytes,
                            locale,
                          )}`
                        : ""}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => void deleteInterview(item.id)}
                  className="rounded-pill border border-line px-3 py-1 text-[12px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  {t("interviews.delete")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>

      <ResumeSection t={t} resumes={resumes} setResumes={setResumes} reload={loadAll} />
        </>
      ) : meta ? (
        <VideosPanel
          t={t}
          locale={locale}
          meta={meta}
          videos={videos}
          loading={videosLoading}
          loadError={videosError}
          expandedId={expandedVideo}
          cleanupState={cleanupState}
          cleanupMessage={cleanupMessage}
          onToggleVideo={(id) =>
            setExpandedVideo((current) => (current === id ? null : id))
          }
          onOpenReport={(id) => void openRecordingReport(id)}
          onDelete={(id) => void deleteRecordingAndInterview(id)}
          onCleanup={() => void runCleanup()}
        />
      ) : null}
    </div>
  );
}

// ── Painel de vídeos ────────────────────────────────────────────────────────

function VideosPanel({
  t,
  locale,
  meta,
  videos,
  loading,
  loadError,
  expandedId,
  cleanupState,
  cleanupMessage,
  onToggleVideo,
  onOpenReport,
  onDelete,
  onCleanup,
}: {
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
  locale: string;
  meta: InterviewMeta;
  videos: InterviewRecordingItem[];
  loading: boolean;
  loadError: boolean;
  expandedId: string | null;
  cleanupState: CleanupState;
  cleanupMessage: string | null;
  onToggleVideo: (id: string) => void;
  onOpenReport: (id: string) => void;
  onDelete: (id: string) => void;
  onCleanup: () => void;
}) {
  const storagePercent =
    meta.storage_limit_bytes > 0
      ? Math.min(100, Math.round((meta.storage_used_bytes / meta.storage_limit_bytes) * 100))
      : 0;
  const serverPercent =
    meta.server_limit_bytes && meta.server_limit_bytes > 0 && meta.server_used_bytes !== null
      ? Math.min(
          100,
          Math.round((meta.server_used_bytes / meta.server_limit_bytes) * 100),
        )
      : 0;
  const isOwner = meta.server_used_bytes !== null && meta.server_limit_bytes !== null;

  return (
    <section className="mt-8" aria-labelledby="interview-videos-title">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h2 id="interview-videos-title" className="text-[18px] font-semibold">
            {t("interviews.videosTitle")}
          </h2>
          <p className="mt-1 max-w-2xl text-[14px] leading-relaxed text-body">
            {t("interviews.videosSubtitle")}
          </p>
        </div>
        <span className="rounded-pill bg-white px-3 py-1 text-[12px] font-medium text-body">
          {t("interviews.videosCount", { count: meta.recording_count })}
        </span>
      </div>

      <div className="rounded-2xl bg-white p-4">
        <div className="flex items-center justify-between gap-2 text-[13px] text-body">
          <span>{t("interviews.videoQuotaLabel")}</span>
          <span>
            {t("interviews.videoQuota", {
              used: formatBytes(meta.storage_used_bytes, locale),
              limit: formatBytes(meta.storage_limit_bytes, locale),
            })}
          </span>
        </div>
        <div className="mt-1 h-1.5 overflow-hidden rounded-pill bg-mist">
          <div
            className="h-full rounded-pill bg-tangerine"
            style={{ width: `${storagePercent}%` }}
          />
        </div>
        {isOwner ? (
          <>
            <div className="mt-4 flex items-center justify-between gap-2 text-[13px] text-body">
              <span>{t("interviews.serverQuotaLabel")}</span>
              <span>
                {t("interviews.videoQuota", {
                  used: formatBytes(meta.server_used_bytes ?? 0, locale),
                  limit: formatBytes(meta.server_limit_bytes ?? 0, locale),
                })}
              </span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-pill bg-mist">
              <div
                className="h-full rounded-pill bg-ink/70"
                style={{ width: `${serverPercent}%` }}
              />
            </div>
            <div className="mt-4 flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
              <div className="min-w-0">
                <p className="text-[13px] font-medium">{t("interviews.cleanupTitle")}</p>
                <p className="text-[12px] leading-relaxed text-body-light">
                  {t("interviews.cleanupHint")}
                </p>
              </div>
              <button
                type="button"
                disabled={cleanupState === "running"}
                onClick={onCleanup}
                className="rounded-pill border border-line px-4 py-1.5 text-[13px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine disabled:cursor-not-allowed disabled:opacity-60"
              >
                {cleanupState === "running"
                  ? t("interviews.cleanupRunning")
                  : t("interviews.cleanupRun")}
              </button>
            </div>
            {cleanupState === "done" && cleanupMessage ? (
              <p aria-live="polite" className="mt-2 text-[12px] text-tangerine-darker">
                {cleanupMessage}
              </p>
            ) : null}
            {cleanupState === "error" ? (
              <p role="alert" className="mt-2 text-[12px] text-tangerine-darker">
                {t("interviews.cleanupError")}
              </p>
            ) : null}
          </>
        ) : null}
      </div>

      {loading && videos.length === 0 ? (
        <div className="mt-4 h-28 animate-pulse rounded-[24px] bg-white" aria-hidden />
      ) : loadError && videos.length === 0 ? (
        <p role="alert" className="mt-4 text-[14px] text-tangerine-darker">
          {t("interviews.videosLoadError")}
        </p>
      ) : videos.length === 0 ? (
        <p className="mt-4 rounded-2xl bg-white px-4 py-4 text-[14px] text-body">
          {t("interviews.videosEmpty")}
        </p>
      ) : (
        <ul className="mt-4 space-y-3">
          {videos.map((video) => {
            const expanded = expandedId === video.session_id;
            const stageTitle = STAGE_TITLE[video.stage]
              ? t(STAGE_TITLE[video.stage])
              : t("interviews.stage0");
            const duration = formatDuration(video.duration_ms);
            const resolution =
              video.width && video.height ? `${video.width}×${video.height}` : "480p";
            const metaLine = t("interviews.videoMeta", {
              duration: duration ?? t("interviews.durationUnknown"),
              resolution,
              size: formatBytes(video.size_bytes, locale),
            });
            return (
              <li key={video.id} className="card rounded-[24px] p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <h3 className="text-[15px] font-semibold">{stageTitle}</h3>
                    <p className="mt-0.5 text-[12px] text-body-light">
                      {t("interviews.recordedAt", {
                        date: formatDate(video.created_at, locale),
                      })}
                      {" · "}
                      {video.target_language}
                      {video.score !== null
                        ? ` · ${t("interviews.scoreLabel", { score: video.score })}`
                        : ""}
                    </p>
                    <p className="mt-0.5 text-[12px] text-body-light">{metaLine}</p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => onToggleVideo(video.session_id)}
                      aria-expanded={expanded}
                      className="rounded-pill bg-tangerine px-4 py-1.5 text-[13px] font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2"
                    >
                      {expanded
                        ? t("interviews.hideVideoPlayer")
                        : t("interviews.watchVideo")}
                    </button>
                    <button
                      type="button"
                      onClick={() => onOpenReport(video.session_id)}
                      className="rounded-pill border border-line px-4 py-1.5 text-[13px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                    >
                      {t("interviews.openReport")}
                    </button>
                    <button
                      type="button"
                      onClick={() => onDelete(video.session_id)}
                      className="rounded-pill border border-line px-4 py-1.5 text-[13px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                    >
                      {t("interviews.deleteRecording")}
                    </button>
                  </div>
                </div>
                {expanded ? (
                  <video
                    key={video.id}
                    controls
                    playsInline
                    preload="metadata"
                    src={`/api/interviews/${video.session_id}/recording`}
                    className="mt-3 w-full rounded-2xl bg-black"
                    style={{ maxHeight: 420 }}
                  />
                ) : null}
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}

// ── Preview da câmera ───────────────────────────────────────────────────────

function PreviewVideo({ stream, label }: { stream: MediaStream; label: string }) {
  const ref = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    const node = ref.current;
    if (!node) return;
    node.srcObject = stream;
    node.muted = true;
    void node.play().catch(() => undefined);
    return () => {
      node.srcObject = null;
    };
  }, [stream]);
  return (
    <video
      ref={ref}
      autoPlay
      muted
      playsInline
      aria-label={label}
      className="aspect-[4/3] w-full scale-x-[-1] object-cover"
    />
  );
}

// ── Chamada ────────────────────────────────────────────────────────────────

interface CallViewProps {
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
  session: InterviewSession;
  currentLine: InterviewTurn;
  progress: { current: number; total: number } | null;
  handsFree: boolean;
  speaking: boolean;
  previewStream: MediaStream | null;
  recordingNow: boolean;
  recordingNotice: string | null;
  recorderState: "idle" | "recording" | "processing";
  recorderError: string | null;
  interim: string;
  interrupted: boolean;
  submitting: boolean;
  feedback: "ok" | "retry" | null;
  showHint: boolean;
  typing: boolean;
  typed: string;
  candidateSaid: string;
  confirmEnd: boolean;
  usingBrowserVoice: boolean;
  error: string | null;
  onToggleHandsFree: () => void;
  onSpeak: () => void;
  onRepeat: () => void;
  onToggleHint: () => void;
  onToggleTyping: () => void;
  onTypedChange: (value: string) => void;
  onSendTyped: () => void;
  onAskEnd: () => void;
  onCancelEnd: () => void;
  onConfirmEnd: () => void;
}

function CallView(props: CallViewProps) {
  const {
    t,
    session,
    currentLine,
    progress,
    handsFree,
    speaking,
    previewStream,
    recordingNow,
    recordingNotice,
    recorderState,
    recorderError,
    interim,
    interrupted,
    submitting,
    feedback,
    showHint,
    typing,
    typed,
    candidateSaid,
    confirmEnd,
    usingBrowserVoice,
    error,
  } = props;
  const recording = recorderState === "recording";
  const processing = recorderState === "processing" || submitting;
  const busy = processing || speaking;

  return (
    <div className="mx-auto max-w-2xl">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="eyebrow">{t("interviews.eyebrow")}</p>
          <h1 className="text-[22px] font-bold tracking-tight sm:text-[26px]">
            {STAGE_TITLE[session.stage] ? t(STAGE_TITLE[session.stage]) : ""}
          </h1>
        </div>
        {progress ? (
          <span className="rounded-pill bg-white px-3 py-1 text-[12px] font-medium text-body">
            {t("interviews.progress", { current: progress.current, total: progress.total })}
          </span>
        ) : null}
      </div>

      {recordingNotice ? (
        <p className="mt-3 rounded-2xl border border-line bg-white px-4 py-3 text-[13px] text-body">
          {recordingNotice}
        </p>
      ) : null}

      <div
        className={`mt-5 grid gap-4 ${previewStream ? "sm:grid-cols-[220px_1fr]" : ""}`}
      >
        {previewStream ? (
          <div className="relative overflow-hidden rounded-[24px] bg-black">
            <PreviewVideo stream={previewStream} label={t("interviews.cameraPreview")} />
            {recordingNow ? (
              <span className="absolute left-2 top-2 inline-flex items-center gap-1 rounded-pill bg-black/60 px-2 py-0.5 text-[11px] font-semibold text-white">
                <span className="h-2 w-2 animate-pulse rounded-full bg-red-500" />
                {t("interviews.recordingBadge")}
              </span>
            ) : null}
          </div>
        ) : null}
        <section
          className="card rounded-[28px] p-5 sm:p-6"
          aria-label={t("interviews.interviewer")}
        >
          <div className="flex items-start gap-4">
            <div
              className={`shrink-0 rounded-full bg-tangerine-soft p-2 transition-transform ${
                speaking ? "animate-pulse scale-105" : ""
              }`}
            >
              <Mascot size={56} />
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-[12px] font-semibold uppercase tracking-[0.12em] text-body-light">
                {t("interviews.interviewer")}
              </p>
              <p
                aria-live="polite"
                className="mt-1 text-[20px] font-semibold leading-snug tracking-tight sm:text-[24px]"
              >
                {currentLine.text}
              </p>
              {showHint && currentLine.translation ? (
                <p className="mt-2 text-[14px] italic text-body">{currentLine.translation}</p>
              ) : null}
              {usingBrowserVoice ? (
                <p className="mt-2 text-[12px] text-body-light">
                  {t("interviews.browserVoice")}
                </p>
              ) : null}
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  onClick={props.onRepeat}
                  className="inline-flex items-center gap-1.5 rounded-pill border border-line px-3 py-1.5 text-[13px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                >
                  <SpeakerIcon size={15} />
                  {t("interviews.repeat")}
                </button>
                {currentLine.translation ? (
                  <button
                    type="button"
                    onClick={props.onToggleHint}
                    className="rounded-pill border border-line px-3 py-1.5 text-[13px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
                  >
                    {showHint ? t("interviews.hideHint") : t("interviews.showHint")}
                  </button>
                ) : null}
                <label className="inline-flex cursor-pointer items-center gap-2 rounded-pill border border-line px-3 py-1.5 text-[13px] font-medium text-body">
                  <input
                    type="checkbox"
                    checked={handsFree}
                    onChange={props.onToggleHandsFree}
                    className="h-3.5 w-3.5 accent-tangerine"
                  />
                  {t("interviews.handsFree")}
                </label>
              </div>
              {handsFree ? (
                <p className="mt-2 text-[12px] leading-relaxed text-body-light">
                  {t("interviews.handsFreeHint")}
                </p>
              ) : null}
            </div>
          </div>
        </section>
      </div>

      {candidateSaid ? (
        <p className="mt-4 rounded-2xl bg-white px-4 py-3 text-[14px] text-body">
          <span className="font-semibold text-ink">{t("interviews.youSaid")}: </span>
          {candidateSaid}
        </p>
      ) : null}

      {feedback ? (
        <p
          aria-live="polite"
          className={`mt-3 rounded-2xl px-4 py-3 text-[14px] ${
            feedback === "ok"
              ? "bg-tangerine-soft text-tangerine-darker"
              : "border border-line bg-white text-body"
          }`}
        >
          {feedback === "ok" ? t("interviews.matchedNote") : t("interviews.retryNote")}
        </p>
      ) : null}

      {interrupted ? (
        <p
          aria-live="polite"
          className="mt-3 rounded-2xl bg-tangerine-soft px-4 py-3 text-[14px] text-tangerine-darker"
        >
          {t("interviews.bargeInNote")}
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="mt-3 text-[14px] text-tangerine-darker">
          {error}
        </p>
      ) : null}
      {recorderError ? (
        <p role="alert" className="mt-3 text-[14px] text-body">
          {recorderError}
        </p>
      ) : null}

      <div className="mt-5 flex flex-col items-center gap-3">
        {typing ? (
          <form
            className="flex w-full gap-2"
            onSubmit={(event) => {
              event.preventDefault();
              props.onSendTyped();
            }}
          >
            <label htmlFor="interview-typed" className="sr-only">
              {t("interviews.typePlaceholder")}
            </label>
            <input
              id="interview-typed"
              value={typed}
              onChange={(event) => props.onTypedChange(event.target.value)}
              placeholder={t("interviews.typePlaceholder")}
              className="min-w-0 flex-1 rounded-pill border border-line px-4 py-2.5 text-[14px] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              autoComplete="off"
            />
            <button
              type="submit"
              disabled={!typed.trim() || processing}
              className="rounded-pill bg-tangerine px-4 py-2.5 text-[14px] font-semibold text-white transition hover:bg-tangerine-dark disabled:opacity-50"
            >
              {t("interviews.send")}
            </button>
          </form>
        ) : (
          <button
            type="button"
            onClick={props.onSpeak}
            disabled={busy}
            aria-pressed={recording}
            className={`flex h-20 w-20 items-center justify-center rounded-full text-white shadow-cta transition focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-tangerine/40 disabled:cursor-not-allowed disabled:opacity-60 ${
              recording ? "bg-tangerine-darker" : "bg-tangerine hover:bg-tangerine-dark"
            }`}
          >
            {recording ? <span className="h-5 w-5 rounded bg-white" /> : <MicIcon size={30} />}
          </button>
        )}
        <p aria-live="polite" className="text-[13px] font-medium text-body">
          {recording
            ? t("interviews.recording")
            : processing
              ? t("interviews.processing")
              : speaking
                ? "…"
                : handsFree
                  ? t("interviews.handsFree")
                  : t("interviews.pushToTalk")}
        </p>
        {recording && interim ? (
          <p className="max-w-md text-center text-[13px] italic text-body-light">
            {t("interviews.interim", { text: interim })}
          </p>
        ) : null}
        {!typing ? (
          <button
            type="button"
            onClick={props.onToggleTyping}
            className="text-[13px] font-medium text-tangerine-darker underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("interviews.typeInstead")}
          </button>
        ) : (
          <button
            type="button"
            onClick={props.onToggleTyping}
            className="text-[13px] font-medium text-body underline underline-offset-4 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("interviews.speak")}
          </button>
        )}
        <p className="text-[12px] text-body-light">
          {t("interviews.saveVideoFirst")}
        </p>
      </div>

      <div className="mt-8 flex flex-col items-center gap-2">
        {confirmEnd ? (
          <div className="flex flex-wrap items-center justify-center gap-2 rounded-2xl bg-white px-4 py-3 text-[14px]">
            <span>{t("interviews.endConfirm")}</span>
            <button
              type="button"
              onClick={props.onConfirmEnd}
              className="rounded-pill bg-tangerine px-4 py-1.5 text-[13px] font-semibold text-white"
            >
              {t("interviews.endYes")}
            </button>
            <button
              type="button"
              onClick={props.onCancelEnd}
              className="rounded-pill border border-line px-4 py-1.5 text-[13px] font-medium text-body"
            >
              {t("interviews.cancel")}
            </button>
          </div>
        ) : (
          <button
            type="button"
            onClick={props.onAskEnd}
            className="text-[13px] font-medium text-body-light underline underline-offset-4 hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("interviews.end")}
          </button>
        )}
      </div>
    </div>
  );
}

// ── Relatório ──────────────────────────────────────────────────────────────

function ReportView({
  t,
  locale,
  session,
  uploadState,
  uploadProgress,
  uploadQuota,
  hasPendingVideo,
  onRetryUpload,
  onDiscardVideo,
  onDeleteRecording,
  onRepeat,
  onBack,
}: {
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
  locale: string;
  session: InterviewSession;
  uploadState: UploadState;
  uploadProgress: number;
  uploadQuota: boolean;
  hasPendingVideo: boolean;
  onRetryUpload: () => void;
  onDiscardVideo: () => void;
  onDeleteRecording: () => void;
  onRepeat: () => void;
  onBack: () => void;
}) {
  const report = session.report;
  const dims = report?.dimensions ?? [];
  const recording = session.recording;
  const readyRecording = recording && recording.status === "ready" ? recording : null;
  const uploading = uploadState === "uploading";

  return (
    <div className="mx-auto max-w-2xl">
      <p className="eyebrow mb-2">{t("interviews.eyebrow")}</p>
      <h1 className="text-[26px] font-bold tracking-tight sm:text-[32px]">
        {t("interviews.reportTitle")}
      </h1>
      <p className="mt-2 text-[15px] text-body">{t("interviews.reportSubtitle")}</p>

      {uploading ? (
        <section className="card mt-5 rounded-[24px] p-4" aria-live="polite">
          <p className="text-[14px] font-medium">
            {t("interviews.videoUploading", { percent: uploadProgress })}
          </p>
          <div className="mt-2 h-2 overflow-hidden rounded-pill bg-mist">
            <div
              className="h-full rounded-pill bg-tangerine transition-[width]"
              style={{ width: `${uploadProgress}%` }}
            />
          </div>
        </section>
      ) : null}

      {uploadState === "error" ? (
        <section className="mt-5 rounded-2xl border border-tangerine/40 bg-tangerine-soft px-4 py-3">
          <p role="alert" className="text-[14px] text-tangerine-darker">
            {uploadQuota ? t("interviews.quotaFull") : t("interviews.videoUploadError")}
          </p>
          <div className="mt-2 flex flex-wrap gap-2">
            {hasPendingVideo ? (
              <button
                type="button"
                onClick={onRetryUpload}
                className="rounded-pill bg-tangerine px-4 py-1.5 text-[13px] font-semibold text-white hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
              >
                {t("interviews.videoRetry")}
              </button>
            ) : null}
            <button
              type="button"
              onClick={onDiscardVideo}
              className="rounded-pill border border-line bg-white px-4 py-1.5 text-[13px] font-medium text-body hover:border-tangerine focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
            >
              {t("interviews.videoDiscard")}
            </button>
          </div>
        </section>
      ) : null}

      {readyRecording ? (
        <section className="card mt-5 rounded-[28px] p-4" aria-label={t("interviews.videoTitle")}>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[15px] font-semibold">{t("interviews.videoTitle")}</h2>
            <span className="text-[12px] text-body-light">
              {t("interviews.videoSize", {
                size: formatBytes(readyRecording.size_bytes, locale),
              })}
            </span>
          </div>
          {/* O player usa Range no backend; o vídeo tem câmera + voz da IA mixada. */}
          <video
            key={readyRecording.id}
            controls
            playsInline
            preload="metadata"
            src={`/api/interviews/${session.id}/recording`}
            className="w-full rounded-2xl bg-black"
            style={{ maxHeight: 420 }}
          />
          <button
            type="button"
            onClick={onDeleteRecording}
            className="mt-3 rounded-pill border border-line px-4 py-1.5 text-[13px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          >
            {t("interviews.deleteRecording")}
          </button>
        </section>
      ) : null}

      {report ? (
        <>
          <section className="card mt-5 flex flex-wrap items-center gap-5 rounded-[28px] p-5 sm:p-6">
            <div className="flex h-24 w-24 shrink-0 items-center justify-center rounded-full border-4 border-tangerine bg-tangerine-soft">
              <span className="text-[30px] font-extrabold text-tangerine-darker">
                {report.score}
              </span>
            </div>
            <div className="min-w-0 flex-1">
              <p className="text-[15px] font-semibold">
                {report.score >= report.pass_score
                  ? t("interviews.passed")
                  : t("interviews.below")}
              </p>
              {session.xp_awarded > 0 ? (
                <p className="mt-1 inline-flex items-center gap-1.5 rounded-pill bg-tangerine-soft px-3 py-1 text-[13px] font-semibold text-tangerine-darker">
                  <SparkleIcon size={14} />
                  {t("interviews.xpEarned", { xp: session.xp_awarded })}
                </p>
              ) : null}
              <ul className="mt-4 space-y-2">
                {dims.map((dim) => {
                  const keyMap: Record<string, TranslationKey> = {
                    participation: "interviews.dimensionParticipation",
                    comprehension: "interviews.dimensionComprehension",
                    fluency: "interviews.dimensionFluency",
                    vocabulary: "interviews.dimensionVocabulary",
                  };
                  const label = keyMap[dim.key] ? t(keyMap[dim.key]) : dim.key;
                  const percent = dim.max > 0 ? Math.round((dim.score / dim.max) * 100) : 0;
                  return (
                    <li key={dim.key}>
                      <div className="flex items-center justify-between text-[13px]">
                        <span className="font-medium">{label}</span>
                        <span className="text-body-light">
                          {dim.key === "fluency" && dim.measured === false
                            ? t("interviews.noTiming")
                            : `${dim.score}/${dim.max}`}
                        </span>
                      </div>
                      <div className="mt-1 h-2 overflow-hidden rounded-pill bg-mist">
                        <div
                          className="h-full rounded-pill bg-tangerine"
                          style={{ width: `${percent}%` }}
                        />
                      </div>
                    </li>
                  );
                })}
              </ul>
              {report.wpm !== null ? (
                <p className="mt-3 text-[12px] text-body-light">
                  {t("interviews.wpm", { wpm: report.wpm })}
                </p>
              ) : null}
            </div>
          </section>

          <section className="mt-5">
            {report.phrases.length > 0 ? (
              <>
            <h2 className="text-[16px] font-semibold">{t("interviews.phrasesTitle")}</h2>
            <ul className="mt-3 space-y-2">
              {report.phrases.map((phrase) => (
                <li
                  key={phrase.text}
                  className="flex items-center gap-3 rounded-2xl bg-white px-4 py-2.5 text-[14px]"
                >
                  {phrase.used ? (
                    <CheckIcon size={16} className="shrink-0 text-tangerine" />
                  ) : (
                    <RotateIcon size={16} className="shrink-0 text-body-light" />
                  )}
                  <span className="min-w-0 flex-1">{phrase.text}</span>
                  <span
                    className={`shrink-0 text-[12px] ${
                      phrase.used ? "text-tangerine-darker" : "text-body-light"
                    }`}
                  >
                    {phrase.used ? t("interviews.phraseUsed") : t("interviews.phraseMissing")}
                  </span>
                </li>
              ))}
            </ul>
              </>
            ) : null}
          </section>
        </>
      ) : (
        <p className="mt-5 rounded-2xl bg-white px-4 py-4 text-[14px] text-body">
          {t("interviews.abandonedNote")}
        </p>
      )}

      <section className="mt-5">
        <h2 className="text-[16px] font-semibold">{t("interviews.transcript")}</h2>
        <ol className="mt-3 space-y-2">
          {session.turns.map((turn) => (
            <li
              key={turn.id}
              className={`rounded-2xl px-4 py-2.5 text-[14px] ${
                turn.role === "interviewer" ? "bg-tangerine-soft" : "ml-6 bg-white"
              }`}
            >
              <span className="block text-[11px] font-semibold uppercase tracking-[0.1em] text-body-light">
                {turn.role === "interviewer" ? t("interviews.interviewer") : t("interviews.you")}
              </span>
              <span className="mt-0.5 block">{turn.text}</span>
              {turn.translation && turn.role === "interviewer" ? (
                <span className="mt-0.5 block text-[12px] italic text-body">
                  {turn.translation}
                </span>
              ) : null}
            </li>
          ))}
        </ol>
      </section>

      <div className="mt-6 flex flex-wrap gap-3">
        <button
          type="button"
          onClick={onRepeat}
          className="inline-flex items-center gap-2 rounded-pill bg-tangerine px-5 py-2.5 text-[14px] font-semibold text-white transition hover:bg-tangerine-dark focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2"
        >
          <MicIcon size={17} />
          {t("interviews.repeatInterview")}
        </button>
        <button
          type="button"
          onClick={onBack}
          className="rounded-pill border border-line bg-white px-5 py-2.5 text-[14px] font-medium text-body transition hover:border-tangerine hover:text-tangerine-darker focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
        >
          {t("interviews.back")}
        </button>
      </div>
    </div>
  );
}

// ── Currículo profissional (CV) ────────────────────────────────────────────

function ResumeSection({
  t,
  resumes,
  setResumes,
  reload,
}: {
  t: (key: TranslationKey, params?: Record<string, string | number>) => string;
  resumes: ResumeItem[];
  setResumes: (value: ResumeItem[]) => void;
  reload: () => Promise<void>;
}) {
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState(false);

  async function refreshResumes() {
    try {
      setResumes(await apiFetch<ResumeItem[]>("/resumes"));
    } catch {
      // mantém a lista atual
    }
  }

  async function save() {
    if (saving) return;
    if (!file && text.trim().length < 40) return;
    setSaving(true);
    setError(false);
    try {
      const form = new FormData();
      if (file) form.append("file", file);
      else form.append("text", text);
      if (title.trim()) form.append("title", title.trim());
      await apiFetch<ResumeItem>("/resumes", { method: "POST", body: form });
      setTitle("");
      setText("");
      setFile(null);
      await refreshResumes();
      await reload();
    } catch {
      setError(true);
    } finally {
      setSaving(false);
    }
  }

  async function activate(id: string) {
    try {
      await apiFetch(`/resumes/${id}/activate`, { method: "POST" });
      await refreshResumes();
    } catch {
      setError(true);
    }
  }

  async function remove(id: string) {
    if (!window.confirm(t("interviews.cvDeleteConfirm"))) return;
    try {
      await apiFetch(`/resumes/${id}`, { method: "DELETE" });
      await refreshResumes();
    } catch {
      setError(true);
    }
  }

  return (
    <section className="mt-10" aria-labelledby="interview-cv-title">
      <h2 id="interview-cv-title" className="text-[18px] font-semibold">
        {t("interviews.cvTitle")}
      </h2>
      <p className="mt-1 max-w-2xl text-[14px] leading-relaxed text-body">
        {t("interviews.cvSubtitle")}
      </p>

      {error ? (
        <p role="alert" className="mt-3 text-[14px] text-tangerine-darker">
          {t("interviews.cvError")}
        </p>
      ) : null}

      {resumes.length === 0 ? (
        <p className="mt-3 text-[14px] text-body-light">{t("interviews.cvEmpty")}</p>
      ) : (
        <ul className="mt-3 space-y-3">
          {resumes.map((resume) => (
            <li key={resume.id} className="card rounded-[24px] p-4">
              <div className="flex flex-wrap items-center gap-2">
                <h3 className="text-[15px] font-semibold">{resume.title}</h3>
                {resume.is_active ? (
                  <span className="rounded-pill bg-tangerine-soft px-2.5 py-0.5 text-[11px] font-semibold text-tangerine-darker">
                    {t("interviews.cvActive")}
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() => void activate(resume.id)}
                    className="rounded-pill border border-line px-2.5 py-0.5 text-[11px] font-medium text-body hover:border-tangerine"
                  >
                    {t("interviews.cvActivate")}
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void remove(resume.id)}
                  className="ml-auto rounded-pill border border-line px-2.5 py-0.5 text-[11px] font-medium text-body hover:border-tangerine hover:text-tangerine-darker"
                >
                  {t("interviews.cvDelete")}
                </button>
              </div>
              {resume.profile.headline ? (
                <p className="mt-1 text-[14px] font-medium">{resume.profile.headline}</p>
              ) : null}
              {resume.profile.summary ? (
                <p className="mt-1 line-clamp-3 text-[13px] leading-relaxed text-body">
                  {resume.profile.summary}
                </p>
              ) : null}
              {resume.profile.skills.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {resume.profile.skills.slice(0, 12).map((skill) => (
                    <span
                      key={skill}
                      className="rounded-pill bg-mist px-2.5 py-0.5 text-[12px] text-body"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
              ) : null}
              {resume.profile.experiences.length > 0 ? (
                <ul className="mt-2 space-y-0.5 text-[13px] text-body">
                  {resume.profile.experiences.slice(0, 4).map((exp, index) => (
                    <li key={`${resume.id}-exp-${index}`}>
                      {[exp.role, exp.company, exp.period].filter(Boolean).join(" · ")}
                    </li>
                  ))}
                </ul>
              ) : null}
            </li>
          ))}
        </ul>
      )}

      <div className="card mt-4 rounded-[24px] p-4">
        <label className="block text-[13px] font-medium text-body">
          {t("interviews.cvTitleLabel")}
          <input
            value={title}
            onChange={(event) => setTitle(event.target.value)}
            placeholder={t("interviews.cvTitlePlaceholder")}
            maxLength={160}
            className="mt-1 w-full rounded-2xl border border-line px-3 py-2 text-[14px] text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          />
        </label>
        <label className="mt-3 block text-[13px] font-medium text-body">
          {t("interviews.cvUploadLabel")}
          <input
            type="file"
            accept=".pdf,.docx,.txt,.md,application/pdf,text/plain,text/markdown,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
            className="mt-1 block w-full text-[13px] text-body file:mr-3 file:rounded-pill file:border-0 file:bg-tangerine-soft file:px-3 file:py-1.5 file:text-[13px] file:font-medium file:text-tangerine-darker"
          />
        </label>
        <label className="mt-3 block text-[13px] font-medium text-body">
          {t("interviews.cvPasteLabel")}
          <textarea
            value={text}
            onChange={(event) => setText(event.target.value)}
            placeholder={t("interviews.cvPastePlaceholder")}
            rows={4}
            className="mt-1 w-full rounded-2xl border border-line px-3 py-2 text-[14px] text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine"
          />
        </label>
        <button
          type="button"
          onClick={() => void save()}
          disabled={saving || (!file && text.trim().length < 40)}
          className="mt-3 rounded-pill bg-tangerine px-5 py-2.5 text-[14px] font-semibold text-white transition hover:bg-tangerine-dark disabled:cursor-not-allowed disabled:opacity-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-tangerine focus-visible:ring-offset-2"
        >
          {saving ? t("interviews.cvSaving") : t("interviews.cvSave")}
        </button>
      </div>
    </section>
  );
}
