(function () {
  "use strict";

  const navbar = document.getElementById("mainNavbar");
  const menu = document.getElementById("mainNav");

  function updateNavbar() {
    if (!navbar) return;
    navbar.classList.toggle("navbar-scrolled", window.scrollY > 24);
  }

  updateNavbar();
  window.addEventListener("scroll", updateNavbar, { passive: true });

  const heroMedia = document.querySelector("[data-hero-video]");
  if (heroMedia) {
    const videoSource = heroMedia.dataset.heroVideo.trim();
    if (videoSource && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const video = document.createElement("video");
      video.className = "hero-video";
      video.autoplay = true;
      video.muted = true;
      video.loop = true;
      video.playsInline = true;
      video.setAttribute("playsinline", "");
      video.setAttribute("aria-hidden", "true");
      const source = document.createElement("source");
      source.src = videoSource;
      source.type = "video/mp4";
      video.appendChild(source);
      video.addEventListener("error", function () { video.remove(); });
      heroMedia.appendChild(video);
    }
  }

  if (menu) {
    menu.querySelectorAll("a.nav-link, a.nav-book-btn").forEach(function (link) {
      link.addEventListener("click", function () {
        if (window.innerWidth < 992) {
          const instance = bootstrap.Collapse.getInstance(menu);
          if (instance) instance.hide();
        }
      });
    });
  }

  if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const items = document.querySelectorAll(".reveal");
    if ("IntersectionObserver" in window) {
      const observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      }, { threshold: 0.12 });
      items.forEach(function (item) { observer.observe(item); });
    } else {
      items.forEach(function (item) { item.classList.add("is-visible"); });
    }
  } else {
    document.querySelectorAll(".reveal").forEach(function (item) {
      item.classList.add("is-visible");
    });
  }
})();
