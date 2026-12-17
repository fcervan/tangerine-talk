/** @type {import('next').NextConfig} */

// O navegador fala sempre com a mesma origem (/api/*). O Next encaminha para
// o FastAPI sem o prefixo, para que os cookies httpOnly funcionem sem CORS.
const apiUrl = process.env.API_INTERNAL_URL ?? "http://localhost:8010";

const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/:path*` }];
  },
  async redirects() {
    // Rota antiga da trilha e telas por habilidade (absorvidas pelo player
    // da trilha) continuam funcionando via redirect para links e bookmarks.
    return [
      { source: "/curriculum", destination: "/sua-trilha", permanent: true },
      { source: "/fala", destination: "/sua-trilha", permanent: true },
      { source: "/escuta", destination: "/sua-trilha", permanent: true },
      { source: "/escrita", destination: "/sua-trilha", permanent: true },
    ];
  },
  async headers() {
    // Assets públicos não têm hash no nome; um cache curto com revalidação
    // evita baixar o mascote e os SVGs de exercício em toda navegação.
    const cache = [
      {
        key: "Cache-Control",
        value: "public, max-age=604800, stale-while-revalidate=86400",
      },
    ];
    return [
      { source: "/mascot.webp", headers: cache },
      { source: "/images/:path*", headers: cache },
    ];
  },
};

export default nextConfig;
