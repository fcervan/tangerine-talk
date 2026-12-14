/* Service worker do Tangerine Talk (Fase 14).
 *
 * Recebe o push enviado pela API e mostra a notificação mesmo com o app
 * fechado. O clique foca uma aba já aberta em `/app` ou abre uma nova.
 */

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = {};
  }

  const title = typeof data.title === "string" && data.title ? data.title : "Tangerine Talk";
  const options = {
    body: typeof data.body === "string" ? data.body : "",
    icon: "/mascot.webp",
    badge: "/mascot.webp",
    tag: typeof data.tag === "string" ? data.tag : "tt-push",
    renotify: true,
    data: { url: typeof data.url === "string" ? data.url : "/app" },
  };

  event.waitUntil(self.registration.showNotification(title, options));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(
    (event.notification.data && event.notification.data.url) || "/app",
    self.location.origin,
  ).href;

  event.waitUntil(
    (async () => {
      const windows = await clients.matchAll({ type: "window", includeUncontrolled: true });
      for (const client of windows) {
        if (client.url === target && "focus" in client) return client.focus();
      }
      return clients.openWindow(target);
    })(),
  );
});
