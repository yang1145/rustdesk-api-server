/* ==========================================================================
   RustDesk API Server - Frontend interactions (vanilla JS, no dependencies)
   ========================================================================== */
(function () {
  "use strict";

  var THEME_KEY = "rd-theme";

  /* ---------- helpers ---------- */
  function $(selector, scope) {
    return (scope || document).querySelector(selector);
  }

  function $all(selector, scope) {
    return Array.prototype.slice.call(
      (scope || document).querySelectorAll(selector)
    );
  }

  function bodyMessage(key, fallback) {
    var value = document.body && document.body.getAttribute("data-msg-" + key);
    return value || fallback;
  }

  /* ---------- theme ---------- */
  function storedTheme() {
    try {
      return localStorage.getItem(THEME_KEY);
    } catch (e) {
      return null;
    }
  }

  function applyTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    syncThemeButtons(theme);
  }

  function toggleTheme() {
    var next =
      document.documentElement.getAttribute("data-theme") === "dark"
        ? "light"
        : "dark";
    try {
      localStorage.setItem(THEME_KEY, next);
    } catch (e) {
      /* storage unavailable */
    }
    applyTheme(next);
  }

  function syncThemeButtons(theme) {
    $all("[data-theme-toggle]").forEach(function (btn) {
      var use = $("use", btn);
      if (use) {
        use.setAttribute("href", theme === "dark" ? "#i-sun" : "#i-moon");
      }
      btn.setAttribute(
        "aria-label",
        theme === "dark"
          ? bodyMessage("light", "切换到亮色模式")
          : bodyMessage("dark", "切换到暗色模式")
      );
    });
  }

  function initTheme() {
    var current = document.documentElement.getAttribute("data-theme");
    if (!current) {
      var preferred = storedTheme();
      if (!preferred) {
        preferred =
          window.matchMedia &&
          window.matchMedia("(prefers-color-scheme: dark)").matches
            ? "dark"
            : "light";
      }
      current = preferred;
    }
    applyTheme(current);
  }

  /* ---------- toast ---------- */
  function toast(message, type, duration) {
    if (!message) return;
    var container = $("#toast-container");
    if (!container) {
      container = document.createElement("div");
      container.id = "toast-container";
      document.body.appendChild(container);
    }

    var icon =
      type === "success"
        ? "i-check-circle"
        : type === "danger"
        ? "i-alert"
        : "i-info";

    var el = document.createElement("div");
    el.className = "rd-toast" + (type ? " is-" + type : "");
    el.setAttribute("role", "status");
    el.innerHTML =
      '<svg class="icon-svg" aria-hidden="true"><use href="#' +
      icon +
      '"></use></svg><span></span>';
    el.querySelector("span").textContent = message;
    container.appendChild(el);

    var life = duration || 3200;
    window.setTimeout(function () {
      el.classList.add("is-hiding");
      window.setTimeout(function () {
        if (el.parentNode) el.parentNode.removeChild(el);
      }, 220);
    }, life);
  }

  /* ---------- copy to clipboard ---------- */
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var area = document.createElement("textarea");
      area.value = text;
      area.setAttribute("readonly", "readonly");
      area.style.position = "fixed";
      area.style.top = "-9999px";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      try {
        var ok = document.execCommand("copy");
        area.parentNode.removeChild(area);
        ok ? resolve() : reject(new Error("copy failed"));
      } catch (err) {
        area.parentNode.removeChild(area);
        reject(err);
      }
    });
  }

  /* ---------- navbar ---------- */
  function initNavbar() {
    $all(".navbar-burger").forEach(function (burger) {
      burger.addEventListener("click", function () {
        var target = document.getElementById(burger.getAttribute("data-target"));
        burger.classList.toggle("is-active");
        burger.setAttribute(
          "aria-expanded",
          burger.classList.contains("is-active") ? "true" : "false"
        );
        if (target) target.classList.toggle("is-active");
      });
    });
  }

  function closeMobileNav() {
    $all(".navbar-burger.is-active").forEach(function (burger) {
      burger.classList.remove("is-active");
      var target = document.getElementById(burger.getAttribute("data-target"));
      if (target) target.classList.remove("is-active");
    });
  }

  /* ---------- table search / filter / sort ---------- */
  function initTableCard(card) {
    var table = $("table[data-table]", card);
    if (!table) return;

    var tbody = $("tbody", table);
    if (!tbody) return;

    var rows = $all("tr[data-row]", tbody);
    var search = $("[data-table-search]", card);
    var chips = $all("[data-status-filter]", card);
    var counter = $("[data-result-count]", card);
    var empty = $("[data-table-empty]", card);
    var activeFilter = "all";

    function normalize(value) {
      return (value || "").toString().toLowerCase();
    }

    function getRowText(row) {
      var explicit = row.getAttribute("data-search");
      return normalize((explicit || "") + " " + row.textContent);
    }

    function applyFilters() {
      var query = normalize(search ? search.value.trim() : "");
      var visible = 0;

      rows.forEach(function (row) {
        var matchesQuery = !query || getRowText(row).indexOf(query) !== -1;
        var status = row.getAttribute("data-status") || "";
        var matchesStatus =
          activeFilter === "all" || status === activeFilter;
        var show = matchesQuery && matchesStatus;
        row.classList.toggle("is-hidden", !show);
        if (show) visible += 1;
      });

      if (counter) {
        counter.textContent = visible + " / " + rows.length;
      }
      if (empty) {
        empty.style.display = visible === 0 ? "block" : "none";
      }
    }

    if (search) {
      search.addEventListener("input", applyFilters);
      search.addEventListener("search", applyFilters);
    }

    chips.forEach(function (chip) {
      chip.addEventListener("click", function () {
        chips.forEach(function (other) {
          other.classList.remove("is-active");
        });
        chip.classList.add("is-active");
        activeFilter = chip.getAttribute("data-status-filter") || "all";
        applyFilters();
      });
    });

    $all("th[data-sort]", table).forEach(function (th) {
      th.addEventListener("click", function () {
        var headers = $all("th[data-sort]", table);
        var index = Array.prototype.indexOf.call(
          th.parentNode.children,
          th
        );
        var type = th.getAttribute("data-sort") || "text";
        var direction = th.classList.contains("sort-asc") ? "desc" : "asc";

        headers.forEach(function (header) {
          header.classList.remove("sort-asc", "sort-desc");
        });
        th.classList.add("sort-" + direction);

        var sorted = rows.slice().sort(function (a, b) {
          var aCell = a.children[index];
          var bCell = b.children[index];
          var aValue =
            (aCell && aCell.getAttribute("data-value")) ||
            (aCell ? aCell.textContent.trim() : "");
          var bValue =
            (bCell && bCell.getAttribute("data-value")) ||
            (bCell ? bCell.textContent.trim() : "");

          if (type === "num") {
            aValue = parseFloat(aValue.replace(/[^0-9.\-]/g, "")) || 0;
            bValue = parseFloat(bValue.replace(/[^0-9.\-]/g, "")) || 0;
            return direction === "asc" ? aValue - bValue : bValue - aValue;
          }

          return direction === "asc"
            ? aValue.localeCompare(bValue, "zh-Hans-CN", { numeric: true })
            : bValue.localeCompare(aValue, "zh-Hans-CN", { numeric: true });
        });

        sorted.forEach(function (row) {
          tbody.appendChild(row);
        });
      });
    });

    applyFilters();
  }

  function initTables() {
    $all("[data-table-card]").forEach(initTableCard);
  }

  /* ---------- modals ---------- */
  function openModal(id) {
    var modal = document.getElementById(id);
    if (modal) modal.classList.add("is-active");
  }

  function closeModal(modal) {
    if (modal) modal.classList.remove("is-active");
  }

  function initModals() {
    document.addEventListener("click", function (event) {
      var opener = event.target.closest("[data-open-modal]");
      if (opener) {
        event.preventDefault();
        openModal(opener.getAttribute("data-open-modal"));
        return;
      }

      var closer = event.target.closest("[data-close-modal]");
      if (closer) {
        event.preventDefault();
        closeModal(closer.closest(".rd-modal"));
        return;
      }

      if (event.target.classList.contains("rd-modal")) {
        closeModal(event.target);
      }
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape") {
        $all(".rd-modal.is-active").forEach(closeModal);
      }
    });
  }

  /* ---------- global click bindings ---------- */
  function initGlobalClicks() {
    document.addEventListener("click", function (event) {
      var toggle = event.target.closest("[data-theme-toggle]");
      if (toggle) {
        event.preventDefault();
        toggleTheme();
        return;
      }

      var copyBtn = event.target.closest("[data-copy], [data-copy-from]");
      if (copyBtn) {
        event.preventDefault();
        var text = copyBtn.getAttribute("data-copy");
        if (!text && copyBtn.hasAttribute("data-copy-from")) {
          var source = document.querySelector(
            copyBtn.getAttribute("data-copy-from")
          );
          text = source ? source.value || source.textContent : "";
        }
        if (!text) return;
        copyText(text)
          .then(function () {
            toast(bodyMessage("copied", "已复制到剪贴板"), "success");
          })
          .catch(function () {
            toast(bodyMessage("copy-failed", "复制失败，请手动复制"), "danger");
          });
        return;
      }

      var pwdBtn = event.target.closest("[data-password-toggle]");
      if (pwdBtn) {
        event.preventDefault();
        var input = document.getElementById(
          pwdBtn.getAttribute("data-password-toggle")
        );
        if (!input) return;
        var show = input.type === "password";
        input.type = show ? "text" : "password";
        var use = $("use", pwdBtn);
        if (use) use.setAttribute("href", show ? "#i-eye-off" : "#i-eye");
        pwdBtn.setAttribute("aria-pressed", show ? "true" : "false");
        return;
      }

      if (event.target.closest(".navbar-menu a")) {
        closeMobileNav();
      }
    });
  }

  /* ---------- boot ---------- */
  initTheme();

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      initNavbar();
      initTables();
      initModals();
      initGlobalClicks();
      syncThemeButtons(document.documentElement.getAttribute("data-theme"));
    });
  } else {
    initNavbar();
    initTables();
    initModals();
    initGlobalClicks();
    syncThemeButtons(document.documentElement.getAttribute("data-theme"));
  }

  window.rdToast = toast;
  window.rdCopy = copyText;
  window.rdOpenModal = openModal;
  window.rdCloseModal = function (id) {
    closeModal(typeof id === "string" ? document.getElementById(id) : id);
  };
})();
