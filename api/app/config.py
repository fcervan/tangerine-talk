"""Configuração central, carregada de variáveis de ambiente.

Nenhum segredo tem valor padrão utilizável: o que falta é tratado como erro
nos pontos que dependem dele, nunca substituído por um valor "conveniente".
A única exceção é o ambiente de desenvolvimento, onde uma chave efêmera é
gerada em memória (e as sessões morrem quando o processo reinicia).
"""

from __future__ import annotations

import secrets
import sys
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    app_secret_key: str = ""
    # Em desenvolvimento, sem APP_SECRET_KEY, a chave é gravada aqui para
    # sobreviver a reinícios (no Docker fica no volume `api_storage`).
    secret_key_file: str = "data/storage/app_secret_key"
    public_base_url: str = "http://localhost:3000"
    allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://localhost:3110",
    ]

    database_url: str = ""

    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 30
    invite_ttl_days: int = 7

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "Tangerine Talk <no-reply@localhost>"
    smtp_tls: bool = True

    redis_url: str = ""
    storage_backend: str = "local"
    audio_retention_days: int = 0
    offline_mode: bool = False
    ollama_base_url: str = ""
    # Tempo limite do teste de conexão, TTS, STT e imagem. É curto de
    # propósito: a UI precisa de resposta rápida nesses casos.
    provider_timeout_seconds: float = 15.0
    # Chat do tutor: uma resposta normal pode levar bem mais que o teste.
    chat_timeout_seconds: float = 90.0

    # Correção dos exercícios. O modo híbrido usa a comparação local e só
    # chama o LLM quando a resposta é de produção/escuta ou quando a
    # comparação local reprova. `always_llm` manda também os acertos locais;
    # `deterministic` desliga o juiz semântico por completo.
    grading_mode: Literal["hybrid", "always_llm", "deterministic"] = "hybrid"
    grading_timeout_seconds: float = 20.0
    grading_min_confidence: float = 0.6
    grading_cache_ttl_days: int = 30

    # Motor de voz local (Kokoro). O modelo fica num volume, fora da imagem.
    kokoro_enabled: bool = True
    kokoro_model_path: str = "models/kokoro/kokoro-v1.0.onnx"
    kokoro_voices_path: str = "models/kokoro/voices-v1.0.bin"
    kokoro_cache_dir: str = "data/storage/kokoro"
    kokoro_speed: float = 1.0
    kokoro_max_concurrency: int = 2

    # Imagens dos exercícios: geração no provedor + cache em disco.
    media_dir: str = "data/storage/media"
    # Entrevistas: cache de TTS e vídeos gravados no volume da API.
    interview_storage_dir: str = "data/storage/interviews"
    # Cotas aceitas para vídeos: 1 GB por usuário, 10 GB no servidor, sem
    # retenção automática (o usuário apaga quando quiser). 480p/15fps.
    interview_user_quota_bytes: int = 1024 * 1024 * 1024
    interview_server_quota_bytes: int = 10 * 1024 * 1024 * 1024
    interview_chunk_size_bytes: int = 2 * 1024 * 1024
    # Limpeza: envios parados viram failed e arquivos órfãos antigos saem.
    interview_upload_stale_hours: int = 24
    interview_orphan_file_hours: int = 24
    interview_cleanup_interval_seconds: float = 6 * 60 * 60
    interview_cleanup_worker_enabled: bool = True
    image_size: str = "1024x1024"
    image_cache_max_mb: int = 512

    # Geração de programas em background. O worker roda dentro da API; em
    # desenvolvimento pode ser desligado para testar a fila manualmente.
    generation_worker_enabled: bool = True
    generation_worker_poll_seconds: float = 5.0
    # Tentativas de validação por lição (a segunda leva os erros do validador).
    generation_lesson_attempts: int = 2
    # Tentativas para erro transitório do provedor (429, timeout, 5xx).
    generation_request_retries: int = 4
    generation_retry_base_seconds: float = 2.0
    generation_retry_max_seconds: float = 60.0
    # Timeout de uma chamada de geração: uma lição leva dezenas de segundos.
    generation_timeout_seconds: float = 180.0
    # Orçamento de tokens por lição (o modelo raciocinador conta junto).
    generation_lesson_max_tokens: int = 6000
    # Lições que podem falhar em sequência antes de abortar o programa.
    generation_max_consecutive_failures: int = 3
    # Job sem heartbeat por este tempo volta para a fila (processo caiu).
    generation_stale_minutes: int = 30
    # No arranque, jobs com heartbeat mais antigo que isto são órfãos.
    generation_startup_grace_seconds: int = 60

    # Web Push (Fase 14). O par VAPID é gerado uma vez e fica no volume, como
    # a chave mestra: sem ele as inscrições dos navegadores não valem.
    push_enabled: bool = True
    vapid_private_key_file: str = "data/storage/vapid_private_key.pem"
    # Contato exigido pelos serviços de push (mailto: ou https:).
    vapid_subject: str = "mailto:tangerine@localhost"
    # Lembrete diário: enviado pelo worker no horário local de cada inscrição.
    push_reminder_enabled: bool = True
    push_reminder_hour: int = 19
    push_reminder_poll_seconds: float = 60.0
    # Tempo que o serviço de push guarda a mensagem se o aparelho estiver off.
    push_ttl_seconds: int = 86_400

    # Qdrant (vetorial). O índice é derivado: sem ele o app funciona, só
    # perde a busca semântica e o grounding do tutor.
    # Desligado por padrão: sem o extra `qdrant` (modelo de embedding) o
    # worker não teria como indexar. Ligue com QDRANT_ENABLED=1.
    qdrant_enabled: bool = False
    qdrant_sync_interval_seconds: float = 30.0
    qdrant_grounding_enabled: bool = True
    qdrant_url: str = "http://127.0.0.1:6333"
    qdrant_api_key: str = ""
    qdrant_timeout: float = 10.0
    embedding_model: str = "BAAI/bge-m3"
    embedding_dim: int = 1024
    collection_prefix: str = "content_v1_"

    @property
    def is_dev(self) -> bool:
        return self.app_env in {"dev", "test"}

    def ensure_secret_key(self) -> None:
        """Garante uma chave utilizável, sem inventar segredo em produção.

        Fora do ambiente de desenvolvimento a chave tem de vir do ambiente. Em
        desenvolvimento ela é persistida em `secret_key_file`: assim o
        container pode reiniciar sem invalidar as chaves de provedor que os
        usuários já salvaram (e sem derrubar as sessões).
        """
        if self.app_secret_key:
            return
        if not self.is_dev:
            raise RuntimeError(
                "APP_SECRET_KEY é obrigatório fora do ambiente de desenvolvimento. "
                "Gere com: openssl rand -hex 32"
            )
        if self.app_env != "test":
            persisted = self._persist_secret_key()
            if persisted is not None:
                self.app_secret_key = persisted
                return
        self.app_secret_key = secrets.token_urlsafe(32)
        print(
            "AVISO: APP_SECRET_KEY não definida. Usando chave efêmera — "
            "as sessões serão invalidadas a cada reinício.",
            file=sys.stderr,
        )

    def _persist_secret_key(self) -> str | None:
        """Lê (ou cria) a chave mestra em disco. Devolve `None` se não der."""
        path = Path(self.secret_key_file)
        try:
            if path.is_file():
                value = path.read_text(encoding="utf-8").strip()
                if len(value) >= 32:
                    return value
            path.parent.mkdir(parents=True, exist_ok=True)
            value = secrets.token_urlsafe(48)
            path.write_text(value, encoding="utf-8")
            path.chmod(0o600)
            print(
                f"AVISO: APP_SECRET_KEY não definida. Usando a chave persistida "
                f"em {path} — ela sobrevive a reinícios.",
                file=sys.stderr,
            )
            return value
        except OSError as exc:
            print(
                f"AVISO: não foi possível persistir a chave mestra em {path}: {exc}",
                file=sys.stderr,
            )
            return None


settings = Settings()
