import type { Metadata } from "next";

import ConsentPreferences from "@/components/ConsentPreferences";
import Footer from "@/components/Footer";
import Navbar from "@/components/Navbar";

export const metadata: Metadata = {
  title: "Privacidade — Tangerine Talk",
  description:
    "O que o Tangerine Talk guarda, o que nunca guarda e como funciona a medição de performance opcional.",
};

const SECTIONS = [
  {
    title: "O que fica na sua conta",
    body: [
      "Nome, e-mail e uma senha guardada como hash Argon2id (nunca em texto puro).",
      "Idiomas, nível, meta diária, progresso nas lições, XP, sequência, revisões e selos.",
      "Chaves de provedores de IA, quando você cadastra: cifradas com Fernet e usadas só no servidor, para falar com o provedor que você escolheu.",
    ],
  },
  {
    title: "O que não guardamos",
    body: [
      "Áudio de prática, por padrão: ele é transcrito e descartado. Retenção só existiria com opt-in explícito, e hoje não existe.",
      "IP, user-agent ou identificadores de rastreio nas métricas de performance.",
      "Qualquer conteúdo de conversa do tutor além do necessário para corrigir a sua resposta.",
    ],
  },
  {
    title: "Medição de performance (opcional)",
    body: [
      "Com o seu aceite, o navegador envia métricas anônimas de Core Web Vitals (LCP, INP, CLS, FCP e TTFB), o valor medido e a rota normalizada — ids viram :id e a query string é descartada.",
      "Nenhuma linha liga a métrica a você: não há conta, IP, cookie ou session id no registo. O objetivo é só descobrir qual tela está lenta.",
      "Sem o aceite, nada é enviado e a biblioteca de medição nem é baixada. Você pode mudar de ideia a qualquer momento.",
    ],
  },
  {
    title: "Provedores de IA",
    body: [
      "Para gerar exercícios, corrigir respostas e sintetizar voz, o conteúdo necessário é enviado ao provedor que você configurou (Groq, OpenAI, OpenRouter, Ollama local, Kokoro etc.).",
      "O Tangerine Talk é open source e auto-hospedável: numa instância sua, esses dados não passam por nós.",
    ],
  },
  {
    title: "Seus direitos",
    body: [
      "Você pode exportar e excluir a sua conta na própria aplicação. A exclusão apaga dados de perfil, progresso, tentativas, chaves e programas.",
      "Dúvidas ou pedidos: abra uma issue no repositório público do projeto.",
    ],
  },
];

export default function PrivacyPage() {
  return (
    <>
      <Navbar />
      <div className="bg-mist">
        <div className="mx-auto max-w-[900px] px-5 py-16 sm:py-20">
          <p className="eyebrow">Privacidade</p>
          <h1 className="mt-3 text-[34px] font-bold leading-[1.1] tracking-tight text-ink sm:text-[44px]">
            Seus dados, <span className="hl">sem letras miúdas</span>.
          </h1>
          <p className="mt-4 max-w-2xl text-[16px] leading-relaxed text-body">
            O Tangerine Talk é gratuito, open source e roda na sua infraestrutura
            se você quiser. Esta página resume o que a aplicação guarda e o que
            ela evita guardar.
          </p>

          <div className="mt-10 space-y-4">
            {SECTIONS.map((section) => (
              <section key={section.title} className="card p-6 sm:p-8">
                <h2 className="text-[20px] font-semibold text-ink">{section.title}</h2>
                <ul className="mt-3 space-y-2">
                  {section.body.map((item) => (
                    <li
                      key={item}
                      className="flex gap-3 text-[15px] leading-relaxed text-body"
                    >
                      <span aria-hidden className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-tangerine" />
                      {item}
                    </li>
                  ))}
                </ul>
                {section.title.startsWith("Medição") ? <ConsentPreferences /> : null}
              </section>
            ))}
          </div>

          <p className="mt-8 text-[13px] text-body">
            Última atualização: dezembro de 2026. O código está em{" "}
            <a
              href="https://github.com/fcervan/tangerine-talk"
              target="_blank"
              rel="noopener noreferrer"
              className="font-medium text-tangerine-dark underline"
            >
              github.com/fcervan/tangerine-talk
            </a>
            .
          </p>
        </div>
      </div>
      <Footer />
    </>
  );
}
