// ParkEzy front end: toasts and the live camera feed. Everything else is HTMX.
(function () {
  "use strict";

  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  // Toasts ------------------------------------------------------------------
  function hideLater(el) {
    setTimeout(() => el.remove(), 4500);
  }

  function showToast(message, level) {
    const box = document.getElementById("toasts");
    if (!box || !message) return;
    const el = document.createElement("div");
    el.className = "toast toast-" + (["success", "danger", "warning"].includes(level) ? level : "success");
    el.textContent = message;
    box.appendChild(el);
    hideLater(el);
  }

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("#toasts [data-autohide]").forEach(hideLater);
    startFeeds();
  });

  // Server responses send HX-Trigger: {"toast": {...}}
  document.body.addEventListener("toast", (e) => showToast(e.detail.message, e.detail.level));

  // Let 422 responses (validation errors) still run their HX-Trigger toast, without swapping.
  document.addEventListener("htmx:beforeSwap", (e) => {
    if (e.detail.xhr.status === 422) {
      e.detail.shouldSwap = false;
      e.detail.isError = false;
    }
  });
  document.addEventListener("htmx:responseError", () => showToast("Something went wrong. Try again.", "danger"));
  document.addEventListener("htmx:sendError", () => showToast("Can't reach the server.", "danger"));

  // Violation snapshots open in a dialog; without JS the link opens the image.
  document.addEventListener("click", (e) => {
    const link = e.target.closest("a[data-lightbox]");
    const dialog = document.getElementById("lightbox");
    if (!link || !dialog || typeof dialog.showModal !== "function") return;
    e.preventDefault();
    const img = link.querySelector("img");
    document.getElementById("lightbox-img").src = link.href;
    document.getElementById("lightbox-img").alt = img ? img.alt : "";
    document.getElementById("lightbox-title").textContent = img ? img.alt.replace(/^Camera snapshot: /, "") : "";
    dialog.showModal();
  });

  // Live camera feed: reload the detector's latest frame once a second -------
  function startFeeds() {
    document.querySelectorAll("img[data-live-src]").forEach((img) => {
      const offline = document.getElementById(img.dataset.offline || "");
      let timer = null;

      img.addEventListener("load", () => {
        img.hidden = false;
        if (offline) offline.hidden = true;
      });
      img.addEventListener("error", () => {
        img.hidden = true;
        if (offline) offline.hidden = false;
      });

      const tick = () => { img.src = img.dataset.liveSrc + "?t=" + Date.now(); };
      const start = () => { if (!timer) timer = setInterval(tick, 1000); };
      const stop = () => { clearInterval(timer); timer = null; };

      tick();
      // A live video feed is content, not decoration, but honour Reduce Motion
      // by refreshing every 5s instead of every second.
      const restart = () => { stop(); if (reduceMotion.matches) timer = setInterval(tick, 5000); else start(); };
      restart();
      reduceMotion.addEventListener("change", restart);
      document.addEventListener("visibilitychange", () => (document.hidden ? stop() : restart()));
    });
  }
})();
