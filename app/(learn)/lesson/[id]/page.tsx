"use client";

import { useParams } from "next/navigation";

import LessonPlayer from "@/components/LessonPlayer";

export default function LessonPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id ?? "";
  return <LessonPlayer lessonId={id} />;
}
