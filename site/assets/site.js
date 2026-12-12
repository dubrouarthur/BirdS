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

  // Le film est partagé avec le chat. Seul un geste de lecture crée le lecteur et déclenche la requête.
  function setupFilm(link, dialog) {
    link.setAttribute("href", "/static/media/petits-robots.mp4");
    if (!dialog || !dialog.showModal) return;
    var status = dialog.querySelector("[role=status]");
    status.querySelector("a").href = link.href;
    link.setAttribute("aria-haspopup", "dialog");
    link.addEventListener("click", function (event) {
      if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      var video = document.createElement("video");
      video.controls = true;
      video.playsInline = true;
      video.preload = "none";
      video.lang = "fr";
      video.setAttribute("aria-labelledby", "film-title");
      video.setAttribute("aria-describedby", "film-info");
      video.poster = "/static/media/petits-robots.jpg";
      video.src = link.href;
      status.hidden = true;
      dialog.appendChild(video);
      dialog.showModal();
      function failed() {
        if (!video.isConnected) return;
        video.hidden = true;
        status.hidden = false;
      }
      video.addEventListener("error", failed);
      video.play().catch(function (error) {
        // Si le navigateur impose un geste sur le lecteur, laisser ses commandes disponibles.
        if (error.name === "NotSupportedError") failed();
      });
    });
    dialog.querySelector("button").addEventListener("click", function () { dialog.close(); });
    dialog.addEventListener("click", function (event) {
      if (event.target === dialog) dialog.close();
    });
    dialog.addEventListener("close", function () {
      var video = dialog.querySelector("video");
      if (!video) return;
      video.pause();
      video.remove();
      video.removeAttribute("src");
      video.load();
      link.focus({ preventScroll: true });
    });
    window.addEventListener("pagehide", function () { if (dialog.open) dialog.close(); });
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
      var film = document.querySelector(".brand-play");
      if (film) setupFilm(film, document.querySelector(".brand-film"));
    }

    // Adresse de contact : une seule constante dans /config.js.
    var mail =
      typeof cfg.CONTACT_EMAIL === "string" &&
      /^[^\s@]+@[^\s@]+$/.test(cfg.CONTACT_EMAIL)
        ? cfg.CONTACT_EMAIL
        : "";
    if (mail) {
      // Une adresse configurée permet aussi de nous écrire sur la version statique du site.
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
        cs[c].hidden = false;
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
  // La page autonome peut fonctionner sans API. Ne proposer le formulaire qu'une fois le service disponible.
  function contact() {
    var form = document.querySelector("[data-message-form]");
    if (!form || !window.fetch) return;
    var en = document.documentElement.lang === "en";
    var T = en
      ? {
          bad: "Check your email address or leave it blank.",
          short: "Please write at least 10 characters.",
          wait: "Sending…",
          ok: "Thank you. Your message has been sent to the Bird team.",
          fail: "We couldn’t confirm delivery. Your message is still here. Try again in a moment.",
          busy: "Please wait a minute before trying again.",
        }
      : {
          bad: "Vérifiez votre adresse e-mail ou laissez ce champ vide.",
          short: "Écrivez au moins 10 caractères.",
          wait: "Envoi en cours…",
          ok: "Merci, votre message a été transmis à l’équipe Bird.",
          fail: "Envoi non confirmé. Votre message est toujours ici. Réessayez dans un instant.",
          busy: "Patientez une minute avant de réessayer.",
        };
    var fields = form.querySelector("fieldset");
    var status = form.querySelector(".wf-status");
    var count = form.querySelector("[data-length]");
    var message = form.elements.message;
    var email = form.elements.email;

    function say(text, kind) {
      status.textContent = text;
      status.setAttribute("data-kind", kind || "");
    }
    function invalid(field, text) {
      say(text, "error");
      field.setAttribute("aria-invalid", "true");
      field.focus();
    }
    function refresh() {
      count.textContent = String(Array.from(message.value.trim()).length);
      message.removeAttribute("aria-invalid");
      email.removeAttribute("aria-invalid");
      say("");
    }

    form.addEventListener("input", refresh);
    form.addEventListener("submit", async function (ev) {
      ev.preventDefault();
      if (fields.disabled || form.hidden) return;
      var text = message.value.trim();
      var address = email.value.trim();
      if (Array.from(text).length < 10) return invalid(message, T.short);
      if (address && !/^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$/.test(address)) return invalid(email, T.bad);
      fields.disabled = true;
      say(T.wait);
      try {
        var response = await fetch("/api/contact", {
          signal: window.AbortSignal && window.AbortSignal.timeout ? window.AbortSignal.timeout(25000) : undefined,
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            message: text,
            email: address,
            name: form.elements.name.value.trim(),
            website: form.elements.website.value,
            lang: en ? "en" : "fr",
          }),
        });
        if (response.ok && (await response.json()).ok === true) {
          form.reset();
          refresh();
          say(T.ok, "ok");
        } else if (response.status === 422) {
          var detail = (await response.json()).detail;
          var code = detail && detail.code;
          say(code === "bad_email" ? T.bad : code === "message_short" ? T.short : T.fail, "error");
        } else {
          say(response.status === 429 ? T.busy : T.fail, "error");
        }
      } catch (_) {
        say(T.fail, "error");
      } finally {
        fields.disabled = false;
        if (status.scrollIntoView && form.getBoundingClientRect().bottom > 0 &&
            form.getBoundingClientRect().top < window.innerHeight)
          status.scrollIntoView({ block: "nearest" });
      }
    });

    fetch("/api/contact", { cache: "no-store" })
      .then(function (response) {
        return response.ok ? response.json() : null;
      })
      .then(function (data) {
        if (!data || data.open !== true) return;
        form.hidden = false;
        refresh();
        var links = document.querySelectorAll("[data-contact-only], [data-reply-hint]");
        for (var i = 0; i < links.length; i++) links[i].hidden = false;
        // Le navigateur a pu chercher l’ancre avant la réponse du serveur.
        if (window.location && window.location.hash === "#contact")
          form.closest("#contact").scrollIntoView();
      })
      .catch(function () {}); // Le site autonome conserve son lien e-mail s’il est configuré.
  }
  function start() {
    ready();
    contact();
  }
  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", start);
  else start();
})();
