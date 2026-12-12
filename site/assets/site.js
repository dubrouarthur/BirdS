/* Bird Models — script unique (thème, menu, liens « Essayer », contact, apparitions, scènes). */
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.add("js");

  // Thème : le même que dans l'application (même origine, « bird.prefs ».theme), sinon l'ancien choix du site
  // (« bird-theme »), sinon le réglage du système. Un « system » choisi dans l'application suit le système.
  var KEY = "bird-theme";
  var PREFS = "bird.prefs";
  function savedTheme(store) {
    var prefs = null;
    try {
      prefs = JSON.parse(store.getItem(PREFS) || "null");
    } catch (e) {}
    if (prefs && typeof prefs === "object" && prefs.theme) {
      return prefs.theme === "light" || prefs.theme === "dark" ? prefs.theme : "";
    }
    var own = store.getItem(KEY);
    return own === "light" || own === "dark" ? own : "";
  }
  // Le bouton du site écrit le choix pour les deux : l'application s'ouvre dans le même thème (ses autres réglages
  // restent tels quels).
  function saveTheme(store, theme) {
    var prefs = {};
    try {
      prefs = JSON.parse(store.getItem(PREFS) || "{}") || {};
    } catch (e) {}
    if (typeof prefs !== "object" || Array.isArray(prefs)) prefs = {};
    prefs.theme = theme;
    store.setItem(PREFS, JSON.stringify(prefs));
    store.setItem(KEY, theme);
  }
  try {
    var saved = savedTheme(localStorage);
    if (saved) root.setAttribute("data-theme", saved);
  } catch (e) {}

  window.BirdSite = { savedTheme: savedTheme, saveTheme: saveTheme }; // tests/js/site.test.mjs

  function currentTheme() {
    var t = root.getAttribute("data-theme");
    if (t) return t;
    return window.matchMedia &&
      matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  function ready() {
    // Liens « Essayer Bird » : une seule constante dans /config.js.
    var cfg = window.BIRD_CONFIG || {};
    var url =
      typeof cfg.TRY_URL === "string" && cfg.TRY_URL ? cfg.TRY_URL : "#essayer";
    var tries = document.querySelectorAll("[data-try]");
    for (var i = 0; i < tries.length; i++) {
      // data-try-qa="brief" : le chat s'ouvre avec cette action rapide prête (/?qa=brief), rien n'est envoyé
      var qa = tries[i].getAttribute("data-try-qa");
      var to = url;
      if (qa && /^[a-z]+$/.test(qa) && url.charAt(0) !== "#")
        to = url + (url.indexOf("?") < 0 ? "?" : "&") + "qa=" + qa;
      tries[i].setAttribute("href", to);
      if (/^https?:/i.test(url)) tries[i].setAttribute("rel", "noopener");
    }
    // [data-app="#reglages-api"] : un panneau précis de l'application (même URL que « Essayer Bird », plus l'ancre).
    // Seulement quand l'API est ouverte dans le déploiement (API_OPEN, /config.js) : sinon le panneau n'existe pas et le
    // lien garde sa cible sur la page, comme sans application configurée (TRY_URL en « #… »).
    if (cfg.API_OPEN === true && url.charAt(0) !== "#") {
      var apps = document.querySelectorAll("[data-app]");
      for (var a = 0; a < apps.length; a++) {
        var hash = apps[a].getAttribute("data-app") || "";
        if (!/^#[a-z0-9-]+$/.test(hash)) continue;
        apps[a].setAttribute("href", url.split("#")[0] + hash);
        if (/^https?:/i.test(url)) apps[a].setAttribute("rel", "noopener");
      }
    }

    // Dans le déploiement intégré, l'Academy est à la racine du chat, hors de /a-propos/.
    // Le lien absolu du HTML reste utilisable sur un site autonome et sans script.
    if (url === "/" && window.location && window.location.pathname.indexOf("/a-propos/") === 0) {
      var academy = document.querySelectorAll("[data-academy]");
      for (var k = 0; k < academy.length; k++)
        academy[k].setAttribute("href", root.lang === "en" ? "/en/academy" : "/academie");
    }

    // Adresse de contact : une seule constante dans /config.js.
    var mail =
      typeof cfg.CONTACT_EMAIL === "string" &&
      /^[^\s@]+@[^\s@]+$/.test(cfg.CONTACT_EMAIL)
        ? cfg.CONTACT_EMAIL
        : "";
    if (mail) {
      // Sans adresse, la section Contact et les boutons qui y mènent restent cachés (aucun lien « Nous écrire »
      // qui ne permette pas d'écrire). Avec une adresse, ils apparaissent et ouvrent un mail.
      var only = document.querySelectorAll("[data-contact-only]");
      for (var o = 0; o < only.length; o++) only[o].removeAttribute("hidden");
      // [data-contact-href] : boutons « Nous écrire », seul le lien change.
      var ch = document.querySelectorAll("[data-contact-href]");
      for (var h = 0; h < ch.length; h++)
        ch[h].setAttribute(
          "href",
          "mailto:" + mail + (ch[h].getAttribute("data-contact-href") || ""),
        );
      var cs = document.querySelectorAll("[data-contact]");
      for (var c = 0; c < cs.length; c++) {
        cs[c].setAttribute("href", "mailto:" + mail);
        cs[c].setAttribute("title", mail);
      }
    }

    // Bouton de thème.
    var tb = document.querySelector(".theme-btn");
    if (tb) {
      var sync = function () {
        tb.setAttribute(
          "aria-pressed",
          currentTheme() === "dark" ? "true" : "false",
        );
      };
      sync();
      var scheme = window.matchMedia && matchMedia("(prefers-color-scheme: dark)");
      if (scheme && scheme.addEventListener) scheme.addEventListener("change", sync);
      tb.addEventListener("click", function () {
        var next = currentTheme() === "dark" ? "light" : "dark";
        root.setAttribute("data-theme", next);
        try {
          saveTheme(localStorage, next);
        } catch (e) {}
        sync();
      });
    }

    // Menu mobile. Le menu suit le bouton dans le DOM : Tab mène directement aux liens.
    var mb = document.querySelector(".menu-btn");
    var nav = document.getElementById("nav");
    if (mb && nav) {
      var isOpen = function () {
        return nav.classList.contains("is-open");
      };
      var close = function () {
        nav.classList.remove("is-open");
        mb.setAttribute("aria-expanded", "false");
      };
      var compact = window.matchMedia && matchMedia("(max-width: 900px)");
      if (compact && compact.addEventListener) compact.addEventListener("change", close);
      mb.addEventListener("click", function () {
        var open = !isOpen();
        nav.classList.toggle("is-open", open);
        mb.setAttribute("aria-expanded", open ? "true" : "false");
        if (open) nav.scrollTop = 0;
      });
      nav.addEventListener("click", function (e) {
        if (e.target.closest("a")) close();
      });
      document.addEventListener("keydown", function (e) {
        if (e.key === "Escape" && isOpen()) {
          close();
          mb.focus();
        }
      });
      document.addEventListener("click", function (e) {
        if (isOpen() && !nav.contains(e.target) && !mb.contains(e.target))
          close();
      });
      document.addEventListener("focusin", function (e) {
        if (isOpen() && !nav.contains(e.target) && e.target !== mb) close();
      });
    }

    // Galerie : un arrêt de tabulation seulement quand elle défile (carrousel sous 640 px), pour qu'on la
    // fasse défiler au clavier ; sur bureau elle tient en entier et ne doit pas ajouter un arrêt vide.
    Array.prototype.forEach.call(document.querySelectorAll(".bento"), function (el) {
      var controls = el.parentNode.querySelector(".feature-controls");
      var buttons = controls && controls.querySelectorAll("button");
      var status = controls && controls.querySelector('[role="status"]');
      var cards = el.children;
      var index = 0;
      function update() {
        if (!controls || controls.hidden) return;
        // Les cartes ont la même largeur. Le dernier cran montre le bord de l'avant-dernière.
        var stride = cards[1].offsetLeft - cards[0].offsetLeft;
        index = Math.max(0, Math.min(cards.length - 1, Math.round(el.scrollLeft / stride)));
        var label = cards[index].querySelector(".bt-tag").textContent;
        var next = label + " · " + (index + 1) + " / " + cards.length;
        if (status.textContent === next) return;
        status.textContent = next;
        buttons[0].setAttribute("aria-disabled", String(index === 0));
        buttons[1].setAttribute("aria-disabled", String(index === cards.length - 1));
      }
      if (controls) {
        Array.prototype.forEach.call(buttons, function (button, i) {
          button.addEventListener("click", function () {
            if (button.getAttribute("aria-disabled") === "true") return;
            var card = cards[index + (i ? 1 : -1)];
            el.scrollLeft = card.offsetLeft - cards[0].offsetLeft;
          });
        });
        el.addEventListener("scroll", update, { passive: true });
      }
      var syncBento = function () {
        var sliding = el.scrollWidth > el.clientWidth + 1 && cards.length > 1;
        if (controls) controls.hidden = !sliding;
        if (sliding) el.setAttribute("tabindex", "0");
        else el.removeAttribute("tabindex");
        update();
      };
      syncBento();
      window.addEventListener("resize", syncBento, { passive: true });
      window.addEventListener("load", syncBento);
    });

    // En-tête : filet au défilement.
    var header = document.querySelector(".site-header");
    if (header) {
      var onScroll = function () {
        header.classList.toggle("is-scrolled", window.scrollY > 8);
      };
      onScroll();
      window.addEventListener("scroll", onScroll, { passive: true });
    }

    scenes();
    loops();

    // Apparitions discrètes : le contenu est visible par défaut (CSS). L'animation ne se joue que pour un
    // élément encore sous l'écran, quand il s'apprête à entrer ; déjà visible ou dépassé, il ne bouge pas.
    var items = document.querySelectorAll(".reveal");
    if (
      !items.length ||
      !("IntersectionObserver" in window) ||
      !window.matchMedia ||
      matchMedia("(prefers-reduced-motion: reduce)").matches
    )
      return;
    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (en) {
          if (!en.isIntersecting) return;
          if (en.boundingClientRect.top >= window.innerHeight - 1)
            en.target.classList.add("is-in");
          io.unobserve(en.target);
        });
      },
      { rootMargin: "0px 0px 25% 0px", threshold: 0 },
    );
    for (var k = 0; k < items.length; k++) io.observe(items[k]);
  }

  // Boucles vidéo (le brief du matin) : muettes, sans son, rien ne se charge avant d'approcher de l'écran.
  // Elles ne jouent qu'à l'écran ; en mouvement réduit (ou sans JavaScript), l'affiche reste et les commandes
  // permettent de la lancer soi-même.
  function loops() {
    var list = document.querySelectorAll("video[data-loop]");
    if (!list.length) return;
    var still =
      !("IntersectionObserver" in window) ||
      !window.matchMedia ||
      matchMedia("(prefers-reduced-motion: reduce)").matches;
    for (var i = 0; i < list.length; i++) {
      var v = list[i];
      v.muted = true;
      if (still) {
        v.setAttribute("controls", "");
        continue;
      }
      v.removeAttribute("controls");
    }
    if (still) return;
    var io = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (en) {
          var v = en.target;
          if (en.isIntersecting) {
            if (v.preload === "none") v.preload = "auto";
            var p = v.play();
            if (p && p.catch) p.catch(function () { v.setAttribute("controls", ""); }); // prettier-ignore
          } else v.pause();
        });
      },
      { threshold: 0.35 },
    );
    for (var k = 0; k < list.length; k++) io.observe(list[k]);
  }

  // Scènes : un échange rejoué en HTML. Sans JavaScript ou en mouvement réduit, l'état final s'affiche.
  //   data-at="ms" : l'élément apparaît ; data-out="ms" : il disparaît ;
  //   data-type / data-stream : son texte s'écrit lettre à lettre / mot à mot pendant data-dur ms.
  function scenes() {
    var list = document.querySelectorAll("[data-scene]");
    if (!list.length) return;
    var still =
      !window.matchMedia ||
      matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (still || !("IntersectionObserver" in window)) return;
    Array.prototype.forEach.call(list, function (scene) {
      var items = Array.prototype.slice.call(
        scene.querySelectorAll("[data-at]"),
      );
      var timers = [];
      var end = 0;
      items.forEach(function (el) {
        var at = +el.getAttribute("data-at") || 0;
        var dur = +el.getAttribute("data-dur") || 0;
        var out = +el.getAttribute("data-out") || 0;
        if (el.hasAttribute("data-type") || el.hasAttribute("data-stream"))
          el._full = el.textContent;
        end = Math.max(end, at + dur, out);
      });
      var hold = +scene.getAttribute("data-hold") || 4000;
      var playing = false;
      // data-first="shown" : le premier échange s'affiche déjà rempli, puis la scène se rejoue.
      var shownFirst = scene.getAttribute("data-first") === "shown";
      function later(fn, ms) {
        timers.push(setTimeout(fn, ms));
      }
      function stop() {
        timers.forEach(clearTimeout);
        timers = [];
        playing = false;
      }
      function write(el, dur, words) {
        var parts = words
          ? el._full.match(/\S+\s*/g) || [el._full]
          : el._full.split("");
        var step = Math.max(16, dur / parts.length);
        var shown = "";
        el.textContent = "";
        parts.forEach(function (part, i) {
          later(function () {
            shown += part;
            el.textContent = shown;
          }, i * step);
        });
      }
      // Hors de l'écran, la scène revient à son état final : on ne retrouve jamais une carte vide.
      function rest() {
        stop();
        scene.classList.remove("is-live");
        items.forEach(function (el) {
          el.classList.remove("is-on", "is-off");
          if (el._full != null) el.textContent = el._full;
        });
      }
      function play() {
        stop();
        playing = true;
        scene.classList.add("is-live");
        items.forEach(function (el) {
          el.classList.remove("is-on", "is-off");
          if (el._full != null) el.textContent = "";
        });
        items.forEach(function (el) {
          var dur = +el.getAttribute("data-dur") || 0;
          later(
            function () {
              el.classList.add("is-on");
              if (el._full != null)
                write(el, dur, el.hasAttribute("data-stream"));
            },
            +el.getAttribute("data-at") || 0,
          );
          if (el.hasAttribute("data-out"))
            later(function () {
              el.classList.add("is-off");
            }, +el.getAttribute("data-out"));
        });
        later(function () {
          if (playing) play();
        }, end + hold);
      }
      var replay = scene.parentNode.querySelector(".scene-replay");
      if (replay) {
        replay.hidden = false;
        replay.addEventListener("click", play);
      }
      new IntersectionObserver(
        function (entries) {
          entries.forEach(function (en) {
            if (en.isIntersecting && !playing) {
              if (shownFirst) {
                playing = true;
                later(play, hold);
              } else play();
            } else if (!en.isIntersecting && playing) {
              rest();
              shownFirst = true; // de retour à l'écran : l'échange complet d'abord, la reprise ensuite
            }
          });
        },
        { threshold: 0.35 },
      ).observe(scene);
    });
  }
  // Webinaire : le formulaire écrit à Bird (POST /api/webinar), qui enregistre côté serveur. Le navigateur ne parle
  // qu'à Bird ; sur un domaine sans l'API (site seul), le formulaire se ferme avec une phrase calme.
  function webinar() {
    var form = document.querySelector("[data-webinar-form]");
    if (!form || !window.fetch) return;
    var en = document.documentElement.lang === "en";
    var T = en
      ? { bad: "Check the email address.", consent: "Tick the box to sign up.", wait: "Sending…",
          ok: "You are signed up. The invitation will reach you by email.", fail: "Sign-ups are unavailable right now; try again in a moment.",
          busy: "Too many tries: wait a minute." }
      : { bad: "Vérifiez l’adresse e-mail.", consent: "Cochez la case pour vous inscrire.", wait: "Envoi…",
          ok: "C’est noté. L’invitation vous arrivera par e-mail.", fail: "Les inscriptions sont indisponibles pour l’instant ; réessayez dans un moment.",
          busy: "Trop d’essais : patientez une minute." }; // prettier-ignore
    var status = form.querySelector(".wf-status");
    var button = form.querySelector("button[type=submit]");
    function say(text, kind) {
      status.textContent = text;
      status.setAttribute("data-kind", kind || "");
    }
    // Inscriptions fermées : la section et les liens qui y mènent disparaissent (jamais un lien vers une promesse
    // « très bientôt »). Le site n'annonce pas de date d'ouverture : c'est l'application qui le fait (règle du
    // propriétaire, tests/test_launch.py).
    function close() {
      var section = form.closest("[data-webinar]");
      if (section) section.hidden = true;
      var links = document.querySelectorAll('a[href="#webinaire"]');
      for (var k = 0; k < links.length; k++) links[k].hidden = true;
    }
    fetch("/api/webinar", { cache: "no-store" })
      .then(function (r) { return r.ok ? r.json() : { open: false }; })
      .then(function (d) { if (!d || d.open !== true) close(); })
      .catch(close); // prettier-ignore
    form.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var email = form.elements.email.value.trim();
      if (!/^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email)) {
        say(T.bad, "error");
        form.elements.email.focus();
        return;
      }
      if (!form.elements.consent.checked) {
        say(T.consent, "error");
        form.elements.consent.focus();
        return;
      }
      button.disabled = true;
      say(T.wait, "");
      fetch("/api/webinar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: email,
          name: form.elements.name.value,
          organisation: form.elements.organisation.value,
          website: form.elements.website.value,
          consent: true,
          lang: en ? "en" : "fr",
        }),
      })
        .then(function (r) {
          if (r.ok) {
            say(T.ok, "ok");
            form.reset();
            form.classList.add("is-done");
          } else say(r.status === 429 ? T.busy : r.status === 422 ? T.bad : T.fail, "error");
        })
        .catch(function () { say(T.fail, "error"); })
        .then(function () { button.disabled = false; }); // prettier-ignore
    });
  }
  function start() {
    ready();
    webinar();
  }
  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", start);
  else start();
})();
