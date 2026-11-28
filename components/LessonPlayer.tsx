"use client";

import { useEffect, useMemo, useRef, useState } from "react";

import {
  ApiError,
  apiFetch,
  jsonBody,
  type CompleteResult,
  type CurriculumLessonDetail,
  type TutorChatResult,
  type TutorCorrectionResult,
  type TutorSttResult,
  type TutorTtsResult,
} from "@/lib/api";
import { useI18n } from "./LocaleProvider";

interface Props {
  lessonId: string;
}

export default function LessonPlayer({ lessonId }: Props) {
  const { t } = useI18n();
  const [lesson, setLesson] = useState<CurriculumLessonDetail | null>(null);
  const [index, setIndex] = useState(0);
  const [answer, setAnswer] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [correct, setCorrect] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [error, setError] = useState(false);
  const [imageFailed, setImageFailed] = useState(false);
  const recognitionRef = useRef<any>(null);

  useEffect(() => {
    let active = true;
    apiFetch<CurriculumLessonDetail>(`/curriculum/lessons/${lessonId}`)
      .then((data) => {
        if (active) setLesson(data);
      })
      .catch(() => {
        if (active) setError(true);
      });
    return () => {
      active = false;
    };
  }, [lessonId]);

  /* Exercício de imagem sem imagem possível (nem estática, nem provedor)
     fica de fora: a lição continua íntegra. */
  const exercises = useMemo(
    () =>
      (lesson?.exercises ?? []).filter(
        (item) => item.type !== "image_naming" || item.image_available,
      ),
    [lesson],
  );

  const exercise = exercises[index] ?? null;
  const total = exercises.length;
  const isLast = index >= total - 1;
  const isImageExercise = exercise?.type === "image_naming";

  /* Imagem que falhou ao carregar (provedor fora do ar): o exercício segue,
     mas sem figura. */
  useEffect(() => {
    setImageFailed(false);
  }, [exercise?.id, exercise?.image_url]);

  function speakWithBrowser(text: string) {
    if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = lesson?.target_language ?? "es-ES";
    window.speechSynthesis.speak(utterance);
  }

  /** Voz do provedor configurado; se falhar, usa a voz do navegador. */
  async function speak(text: string) {
    const language = lesson?.target_language ?? "es-ES";
    try {
      const result = await apiFetch<TutorTtsResult>("/tutor/tts", {
        method: "POST",
        body: jsonBody({ text, language }),
      });
      if (result.ok && result.audio_base64) {
        const source = `data:${result.content_type ?? "audio/mpeg"};base64,${result.audio_base64}`;
        const audio = new Audio(source);
        await audio.play();
        return;
      }
    } catch {
      // Sem rota de TTS (ou falha): usamos a voz do navegador.
    }
    speakWithBrowser(text);
  }

  function listenWithBrowser(language: string) {
    const SR =
      (window as any).SpeechRecognition ||
      (window as any).webkitSpeechRecognition;
    if (!SR) {
      setNotice("Reconhecimento de voz não disponível neste navegador.");
      setListening(false);
      return;
    }
    const recognition = new SR();
    recognition.lang = language;
    recognition.interimResults = false;
    recognition.onresult = (event: any) => {
      const transcript = event.results[0][0].transcript;
      setAnswer(transcript);
      setListening(false);
    };
    recognition.onerror = () => setListening(false);
    recognition.onend = () => setListening(false);
    recognitionRef.current = recognition;
    setListening(true);
    recognition.start();
  }

  function blobToBase64(blob: Blob): Promise<string> {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result ?? "");
        resolve(result.includes(",") ? result.split(",")[1] : result);
      };
      reader.onerror = () => reject(reader.error);
      reader.readAsDataURL(blob);
    });
  }

  /** STT do provedor configurado; se falhar, usa o reconhecimento do navegador. */
  async function startListening() {
    const language = lesson?.target_language ?? "es-ES";
    if (
      typeof navigator !== "undefined" &&
      navigator.mediaDevices?.getUserMedia &&
      typeof window !== "undefined" &&
      "MediaRecorder" in window
    ) {
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        const recorder = new MediaRecorder(stream);
        const chunks: BlobPart[] = [];
        recorder.ondataavailable = (event) => {
          if (event.data.size > 0) chunks.push(event.data);
        };
        recorder.onstop = async () => {
          stream.getTracks().forEach((track) => track.stop());
          const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
          try {
            const audioBase64 = await blobToBase64(blob);
            const result = await apiFetch<TutorSttResult>("/tutor/stt", {
              method: "POST",
              body: jsonBody({
                audio_base64: audioBase64,
                content_type: blob.type,
                language,
              }),
            });
            if (result.ok && result.text) {
              setAnswer(result.text);
              setListening(false);
              return;
            }
          } catch {
            // Sem rota de STT (ou falha): usamos o navegador.
          }
          listenWithBrowser(language);
        };
        recorder.start();
        setListening(true);
        window.setTimeout(() => {
          if (recorder.state === "recording") recorder.stop();
        }, 6000);
        return;
      } catch {
        // Sem permissão de microfone: usamos o navegador.
      }
    }
    listenWithBrowser(language);
  }

  async function check() {
    if (!exercise) return;
    setBusy(true);
    setError(false);
    try {
      if (exercise.type === "multiple_choice") {
        const ok = answer.trim().toLowerCase() === exercise.answer.trim().toLowerCase();
        setCorrect(ok);
        setFeedback(ok ? "Correto!" : `Resposta esperada: ${exercise.answer}`);
      } else {
        const result = await apiFetch<TutorCorrectionResult>("/tutor/correct", {
          method: "POST",
          body: jsonBody({
            expected: exercise.answer,
            answer: answer.trim() || "(vazio)",
            context: isImageExercise ? t("curriculum.imagePrompt") : exercise.prompt,
          }),
        });
        setCorrect(result.correct);
        setFeedback(result.feedback || (result.correct ? "Correto!" : "Tente de novo."));
        if (!result.ok) setError(true);
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setNotice(err.message);
      } else {
        setError(true);
      }
    } finally {
      setBusy(false);
    }
  }

  async function hint() {
    if (!exercise) return;
    setBusy(true);
    try {
      const context = isImageExercise
        ? t("curriculum.imagePrompt")
        : exercise.prompt;
      const result = await apiFetch<TutorChatResult>("/tutor/chat", {
        method: "POST",
        body: jsonBody({
          task: "feedback",
          messages: [
            {
              role: "system",
              content:
                "Você é um tutor de idiomas. Dê uma dica curta, sem revelar a resposta, no idioma da interface.",
            },
            {
              role: "user",
              content: `Exercício: ${context}\nResposta esperada (não revele): ${exercise.answer}`,
            },
          ],
        }),
      });
      setNotice(result.content || result.message);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  async function finish() {
    if (!lesson) return;
    setBusy(true);
    try {
      const result = await apiFetch<CompleteResult>(
        `/curriculum/lessons/${lesson.id}/complete`,
        { method: "POST", body: jsonBody({}) },
      );
      setNotice(
        result.status === "completed"
          ? `Lição concluída! +${result.xp_earned} XP.`
          : "Esta lição já estava concluída.",
      );
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }

  function next() {
    setAnswer("");
    setFeedback(null);
    setCorrect(null);
    setIndex((i) => i + 1);
  }

  if (error && !lesson) {
    return <p className="text-sm text-red-700">{t("curriculum.error")}</p>;
  }
  if (!lesson) {
    return <p className="text-sm text-body">{t("common.loading")}</p>;
  }

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Tangerine Talk</p>
        <h1 className="h2 mt-2">{lesson.title}</h1>
        <p className="mt-2 text-sm text-body">
          Exercício {Math.min(index + 1, total)} de {total}
        </p>
      </header>

      {exercise && (
        <section className="card p-5 sm:p-6">
          <p className="text-[11px] font-semibold uppercase tracking-wide text-tangerine-dark">
            {isImageExercise ? t("curriculum.imageType") : exercise.type}
          </p>
          {isImageExercise && exercise.image_url && !imageFailed && (
            <figure className="mt-3">
              <img
                src={exercise.image_url}
                alt={t("curriculum.imageAlt")}
                width={512}
                height={512}
                onError={() => setImageFailed(true)}
                className="w-full max-w-sm rounded-2xl border border-line bg-white object-cover"
              />
            </figure>
          )}
          {isImageExercise && imageFailed && (
            <p className="mt-3 rounded-xl bg-mist px-4 py-3 text-xs text-body">
              {t("curriculum.imageUnavailable")}
            </p>
          )}
          <p className="mt-2 text-lg font-medium text-ink">
            {isImageExercise ? t("curriculum.imagePrompt") : exercise.prompt}
          </p>
          {exercise.options && (
            <div className="mt-4 grid gap-2 sm:grid-cols-2">
              {exercise.options.map((opt) => (
                <button
                  key={opt}
                  type="button"
                  onClick={() => setAnswer(opt)}
                  className={`rounded-2xl border px-4 py-3 text-sm transition ${
                    answer === opt
                      ? "border-tangerine bg-tangerine-tint text-ink"
                      : "border-line bg-white text-body hover:border-tangerine"
                  }`}
                >
                  {opt}
                </button>
              ))}
            </div>
          )}
          {!exercise.options && (
            <textarea
              value={answer}
              onChange={(e) => setAnswer(e.target.value)}
              rows={3}
              className="mt-4 w-full rounded-2xl border border-line bg-white px-4 py-3 text-sm text-ink focus:border-tangerine focus:outline-none"
              placeholder="Sua resposta…"
            />
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void speak(isImageExercise ? exercise.answer : exercise.prompt)}
              className="rounded-pill border border-line px-4 py-2 text-xs font-medium text-body hover:border-tangerine"
            >
              🔊 Ouvir
            </button>
            <button
              type="button"
              onClick={() => void startListening()}
              disabled={listening}
              className="rounded-pill border border-line px-4 py-2 text-xs font-medium text-body hover:border-tangerine disabled:opacity-60"
            >
              {listening ? "Ouvindo…" : "🎤 Falar"}
            </button>
            <button
              type="button"
              onClick={() => void check()}
              disabled={busy}
              className="rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white hover:bg-tangerine-dark disabled:opacity-60"
            >
              {busy ? "Verificando…" : "Verificar"}
            </button>
            <button
              type="button"
              onClick={() => void hint()}
              disabled={busy}
              className="rounded-pill border border-line px-4 py-2 text-xs font-medium text-body hover:border-tangerine disabled:opacity-60"
            >
              💡 Dica
            </button>
          </div>

          {feedback && (
            <p
              className={`mt-4 rounded-xl px-4 py-3 text-sm ${
                correct ? "bg-emerald-50 text-emerald-700" : "bg-red-50 text-red-700"
              }`}
            >
              {feedback}
            </p>
          )}
          {notice && (
            <p className="mt-4 rounded-xl bg-mist px-4 py-3 text-sm text-body">{notice}</p>
          )}
        </section>
      )}

      <div className="flex flex-wrap gap-2">
        {!isLast && (
          <button
            type="button"
            onClick={next}
            className="rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white hover:bg-tangerine-dark"
          >
            Próximo
          </button>
        )}
        {isLast && (
          <button
            type="button"
            onClick={() => void finish()}
            disabled={busy}
            className="rounded-pill bg-tangerine px-5 py-2 text-sm font-semibold text-white hover:bg-tangerine-dark disabled:opacity-60"
          >
            {busy ? "Registrando…" : "Concluir lição"}
          </button>
        )}
        <a
          href="/curriculum"
          className="rounded-pill border border-line px-5 py-2 text-sm font-medium text-body hover:border-tangerine"
        >
          Voltar à trilha
        </a>
      </div>
    </div>
  );
}
