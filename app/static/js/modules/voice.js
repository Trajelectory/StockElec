/* Commande vocale : bouton micro de la barre du haut (ou touche V).
   1. On enregistre la phrase (MediaRecorder : Firefox, Chrome…), arrêt tout seul après un silence.
   2. StockElec la transcrit sur le PC (faster-whisper, hors ligne) et cherche dans le stock.
   3. La réponse s'affiche, est lue à voix haute (synthèse vocale du navigateur) et les bacs s'allument.
   Sans faster-whisper côté serveur, on se rabat sur la reconnaissance du navigateur s'il en a une. */

const SILENCE_MS = 1200, MAX_MS = 9000, ATTENTE_MS = 6000, SEUIL = 0.02;   // seuil adapté au bruit de fond, plafonné
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const lire = (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } };
const garder = (k, v) => { try { localStorage.setItem(k, v); } catch { /* navigation privée */ } };

export function initVoice() {
  const btn = document.querySelector("[data-voice]");
  if (!btn) return;
  const Native = window.SpeechRecognition || window.webkitSpeechRecognition;
  let serveur = null, occupe = false, stop = null;

  const panel = document.createElement("div");
  panel.className = "vx"; panel.hidden = true;
  panel.setAttribute("role", "dialog"); panel.setAttribute("aria-label", "Commande vocale");
  panel.innerHTML = `
    <div class="vx__tete"><span class="vx__etat" data-vx-etat></span>
      <button type="button" class="vx__ico" data-vx-son title="Réponse parlée"></button>
      <button type="button" class="vx__ico" data-vx-fermer aria-label="Fermer">✕</button></div>
    <div class="vx__niveau" aria-hidden="true"><i data-vx-niveau></i></div>
    <p class="vx__entendu" data-vx-entendu></p>
    <p class="vx__dit" data-vx-dit aria-live="polite"></p>
    <ul class="vx__res" data-vx-res></ul>
    <div class="vx__pied"><button type="button" class="btn btn--ghost btn--sm" data-vx-encore>Encore</button>
      <button type="button" class="btn btn--ghost btn--sm" data-vx-off>Éteindre les LED</button>
      <span class="vx__aide">« StockElec, cherche les WS2812B » · touche V</span></div>`;
  document.body.append(panel);
  const $ = (s) => panel.querySelector(s);
  const etat = (txt, cls = "") => { $("[data-vx-etat]").textContent = txt; panel.dataset.mode = cls; btn.dataset.mode = cls; };
  const son = () => lire("se-voix-son", "1") === "1";
  const peindreSon = () => { $("[data-vx-son]").textContent = son() ? "🔊" : "🔇"; $("[data-vx-son]").setAttribute("aria-pressed", son()); };
  peindreSon();

  function parler(txt) {
    if (!son() || !window.speechSynthesis || !txt) return;
    speechSynthesis.cancel();
    const u = new SpeechSynthesisUtterance(txt);
    u.lang = "fr-FR";
    const v = speechSynthesis.getVoices().find((x) => x.lang?.toLowerCase().startsWith("fr"));
    if (v) u.voice = v;
    speechSynthesis.speak(u);
  }

  function afficher(r) {
    $("[data-vx-entendu]").textContent = r.entendu ? `« ${r.entendu} »` : "";
    $("[data-vx-dit]").textContent = r.dit || "";
    $("[data-vx-res]").innerHTML = (r.resultats || []).map((x) => `<li><a href="${esc(x.url)}">${esc(x.nom)}</a>
      <span>${esc(x.boitier)}</span><span class="mono">${esc(x.ou || "non rangé")}</span><span class="vx__q${x.qte > 0 ? "" : " is-zero"}">${esc(x.qte)}</span></li>`).join("");
    etat(r.ok ? (r.leds ? `${r.leds} LED allumée${r.leds > 1 ? "s" : ""}` : "Réponse") : "Hmm…", r.ok ? "ok" : "err");
    parler(r.parle || r.dit);
  }

  async function envoyer(url, opts) {
    etat("Je réfléchis…", "busy");
    try {
      const r = await fetch(url, opts);
      afficher(await r.json());
    } catch {
      afficher({ ok: false, dit: "StockElec ne répond pas." });
    }
  }

  async function etatServeur() {
    try { serveur = await (await fetch("/voix/etat")).json(); } catch { serveur = null; }
    return serveur;
  }

  async function ecouterServeur() {
    let flux;
    try {
      flux = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
    } catch {
      return afficher({ ok: false, dit: location.hostname === "localhost" || location.hostname === "127.0.0.1" || location.protocol === "https:"
        ? "Micro refusé : autorise-le dans le navigateur (icône à gauche de l'adresse)."
        : "Le navigateur n'autorise le micro qu'en HTTPS ou sur 127.0.0.1." });
    }
    const rec = new MediaRecorder(flux), morceaux = [];
    const ctx = new AudioContext(), an = ctx.createAnalyser();
    ctx.createMediaStreamSource(flux).connect(an);
    if (ctx.state === "suspended") await ctx.resume().catch(() => {});   // Firefox : contexte créé après un await
    const buf = new Float32Array(an.fftSize);
    const t0 = performance.now();
    let parle = false, calme = t0, fini = false, fond = 0, nFond = 0, crete = 0;
    rec.ondataavailable = (e) => e.data.size && morceaux.push(e.data);
    const terminer = (envoi) => {
      if (fini) return; fini = true;
      rec.onstop = () => {
        flux.getTracks().forEach((t) => t.stop()); ctx.close();
        $("[data-vx-niveau]").style.width = "0";
        if (!envoi) { occupe = false; return afficher({ ok: false, dit: "Annulé." }); }
        // on envoie toujours : c'est Whisper qui décide s'il y avait une phrase, pas notre détecteur de niveau
        const fd = new FormData();
        fd.append("audio", new Blob(morceaux, { type: rec.mimeType }), "phrase");
        envoyer("/voix/ecouter", { method: "POST", body: fd }).finally(() => { occupe = false; });
      };
      rec.stop();
    };
    stop = () => terminer(true);
    rec.start(250);
    etat("J'écoute…", "rec");
    (function mesure() {
      if (fini) return;
      an.getFloatTimeDomainData(buf);
      const rms = Math.sqrt(buf.reduce((s, v) => s + v * v, 0) / buf.length), now = performance.now();
      crete = Math.max(crete, rms);
      if (now - t0 < 300) { fond += rms; nFond++; }                       // bruit de fond des 300 premières ms
      const seuil = Math.min(SEUIL, Math.max(0.004, (nFond ? fond / nFond : 0) * 2.5 + 0.003));
      $("[data-vx-niveau]").style.width = `${Math.min(100, rms * 900)}%`;
      if (now - t0 >= 300 && rms > seuil) { parle = true; calme = now; }
      if ((parle && now - calme > SILENCE_MS) || now - t0 > MAX_MS || (!parle && now - t0 > ATTENTE_MS)) return terminer(true);
      requestAnimationFrame(mesure);
    })();
  }

  function ecouterNatif() {
    const r = new Native();
    r.lang = "fr-FR"; r.interimResults = true;
    let texte = "";
    r.onresult = (e) => { texte = [...e.results].map((x) => x[0].transcript).join(" "); $("[data-vx-entendu]").textContent = `« ${texte} »`; };
    r.onend = () => {
      stop = null;
      if (!texte) { occupe = false; return afficher({ ok: false, dit: "Je n'ai rien entendu." }); }
      envoyer("/voix/texte", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ texte }) })
        .finally(() => { occupe = false; });
    };
    r.onerror = () => {};
    stop = () => r.stop();
    etat("J'écoute…", "rec");
    r.start();
  }

  async function lancer() {
    if (occupe) { stop?.(); return; }
    panel.hidden = false;
    $("[data-vx-entendu]").textContent = ""; $("[data-vx-dit]").textContent = ""; $("[data-vx-res]").innerHTML = "";
    window.speechSynthesis?.cancel();
    occupe = true;
    const s = serveur?.statut === "pret" ? serveur : await etatServeur();
    if (s?.installe && s.statut !== "erreur" && window.MediaRecorder) {
      if (s.statut === "chargement") etat("Préparation du modèle vocal (le premier coup peut être long)…", "busy");
      return ecouterServeur();
    }
    if (Native) return ecouterNatif();
    occupe = false;
    afficher({ ok: false, dit: s?.statut === "erreur" ? `Modèle vocal en erreur : ${s.erreur}`
      : "Commande vocale indisponible : installe faster-whisper sur le PC (pip install faster-whisper), puis relance StockElec." });
  }

  btn.addEventListener("click", lancer);
  $("[data-vx-encore]").addEventListener("click", lancer);
  $("[data-vx-fermer]").addEventListener("click", () => { stop?.(); panel.hidden = true; window.speechSynthesis?.cancel(); });
  $("[data-vx-son]").addEventListener("click", () => { garder("se-voix-son", son() ? "0" : "1"); peindreSon(); if (!son()) speechSynthesis?.cancel(); });
  $("[data-vx-off]").addEventListener("click", () => fetch("/leds/eteindre", { method: "POST" }).then(() => etat("LED éteintes", "")));
  document.addEventListener("keydown", (e) => {
    const t = e.target, saisie = t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName);
    if (e.key === "Escape" && !panel.hidden) { stop?.(); panel.hidden = true; return; }
    if (saisie || e.ctrlKey || e.metaKey || e.altKey || e.repeat || e.key.toLowerCase() !== "v") return;
    e.preventDefault(); lancer();
  });
  etatServeur();     // lance le chargement du modèle en arrière-plan dès l'ouverture d'une page
}
