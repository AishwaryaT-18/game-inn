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

  const heroMedia = document.querySelector(".hero-media");
  const heroVideo = heroMedia && heroMedia.querySelector("video");
  if (heroMedia && heroVideo) {
    function showPoster() {
      heroMedia.classList.remove("video-ready");
      heroMedia.classList.add("video-unavailable");
    }

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      heroVideo.pause();
      showPoster();
    } else {
      heroVideo.addEventListener("playing", function () {
        heroMedia.classList.add("video-ready");
        heroMedia.classList.remove("video-unavailable");
      });
      heroVideo.addEventListener("error", showPoster);
      if (!heroVideo.paused && heroVideo.readyState >= 2) {
        heroMedia.classList.add("video-ready");
      }
      const playback = heroVideo.play();
      if (playback && typeof playback.catch === "function") {
        playback.catch(showPoster);
      }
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
