import dynamic from "next/dynamic";

import LenisProvider from "@/components/LenisProvider";
import Navbar from "@/components/Navbar";
import Hero from "@/components/Hero";
import Features from "@/components/Features";
import Languages from "@/components/Languages";
import Footer from "@/components/Footer";

/**
 * Seções abaixo da dobra em chunks próprios.
 *
 * O SSR continua ligado (o HTML chega completo, sem depender de JS para ler o
 * conteúdo); o que muda é que o JS de GSAP/ScrollTrigger, do bento e do CTA só
 * é baixado quando o chunk da seção carrega, fora do caminho crítico do Hero.
 */
const Scrolly = dynamic(() => import("@/components/Scrolly"));
const Bento = dynamic(() => import("@/components/Bento"));
const CtaStats = dynamic(() => import("@/components/CtaStats"));

export default function Home() {
  return (
    <LenisProvider>
      <Navbar />
      <div>
        <Hero />
        <Features />
        <Scrolly />
        <Bento />
        <Languages />
        <CtaStats />
      </div>
      <Footer />
    </LenisProvider>
  );
}
