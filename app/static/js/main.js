/**
 * BlueMoon v1.0 — Tiện ích JavaScript thuần (Vanilla JS) chuẩn UI/UX dùng chung.
 * Gồm: Toast Notification, Modal xác nhận dùng chung (data-confirm-*),
 * chống bấm đúp submit form (spinner), cảnh báo rời trang (.track-dirty),
 * Topbar dropdown click fallback, Command Palette (Ctrl+K) & CSRF helper.
 */
(function () {
  "use strict";

  const dirtyForms = new Set();

  function getCsrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") : "";
  }

  function formatVND(amount) {
    const num = Math.round(Number(amount) || 0);
    return num.toString().replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  }

  function printReport() {
    window.print();
  }

  async function fetchJSON(url, options) {
    const opts = Object.assign({ method: "GET", headers: {} }, options || {});
    const method = (opts.method || "GET").toUpperCase();
    if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
      opts.headers["X-CSRFToken"] = getCsrfToken();
      if (!opts.headers["Content-Type"] && !(opts.body instanceof FormData)) {
        opts.headers["Content-Type"] = "application/json";
      }
    }
    opts.headers["X-Requested-With"] = "XMLHttpRequest";
    const resp = await fetch(url, opts);
    return resp.json();
  }

  // --------------------------------------------------------------------------
  // 1. Toast Notification
  // --------------------------------------------------------------------------
  function setupToastLifecycle(toastEl) {
    const closeBtn = toastEl.querySelector(".bm-toast-close");
    const dismiss = function () {
      toastEl.style.transition = "opacity 0.18s ease, transform 0.18s ease";
      toastEl.style.opacity = "0";
      toastEl.style.transform = "translateY(-6px)";
      setTimeout(function () {
        toastEl.remove();
      }, 190);
    };

    if (closeBtn) {
      closeBtn.addEventListener("click", dismiss);
    }

    if (toastEl.getAttribute("data-auto-hide") === "true") {
      let remaining = 4000;
      let startedAt = Date.now();
      let timerId = setTimeout(dismiss, remaining);

      toastEl.addEventListener("mouseenter", function () {
        clearTimeout(timerId);
        remaining = Math.max(0, remaining - (Date.now() - startedAt));
      });

      toastEl.addEventListener("mouseleave", function () {
        startedAt = Date.now();
        timerId = setTimeout(dismiss, remaining);
      });
    }
  }

  function showToast(message, category) {
    const container = document.getElementById("bmToastContainer");
    if (!container) return;
    const cat = ["success", "info", "warning", "danger"].includes(category)
      ? category
      : "info";
    const autoHide = cat === "success" || cat === "info";
    const iconMap = {
      success: "bi-check-circle-fill",
      info: "bi-info-circle-fill",
      warning: "bi-exclamation-circle-fill",
      danger: "bi-exclamation-triangle-fill",
    };

    const toastEl = document.createElement("div");
    toastEl.className = "bm-toast bm-toast-" + cat;
    toastEl.setAttribute("role", autoHide ? "status" : "alert");
    toastEl.setAttribute("data-auto-hide", autoHide ? "true" : "false");

    const bodyEl = document.createElement("div");
    bodyEl.className = "bm-toast-body";

    const iconEl = document.createElement("i");
    iconEl.className = "bi bm-toast-icon " + iconMap[cat];
    iconEl.setAttribute("aria-hidden", "true");

    const msgEl = document.createElement("div");
    msgEl.className = "bm-toast-message";
    msgEl.textContent = message;

    const btnEl = document.createElement("button");
    btnEl.type = "button";
    btnEl.className = "btn-close btn-sm bm-toast-close";
    btnEl.setAttribute("aria-label", "Đóng thông báo");

    bodyEl.appendChild(iconEl);
    bodyEl.appendChild(msgEl);
    bodyEl.appendChild(btnEl);
    toastEl.appendChild(bodyEl);

    if (autoHide) {
      const progressEl = document.createElement("div");
      progressEl.className = "bm-toast-progress";
      progressEl.setAttribute("aria-hidden", "true");
      toastEl.appendChild(progressEl);
    }

    container.appendChild(toastEl);
    setupToastLifecycle(toastEl);
  }

  function initToasts() {
    document.querySelectorAll("#bmToastContainer .bm-toast").forEach(setupToastLifecycle);
  }

  // --------------------------------------------------------------------------
  // 2. Nút loading chống bấm đúp khi submit form
  // --------------------------------------------------------------------------
  function applySubmitLoading(form) {
    if (form.hasAttribute("data-no-loading")) return;
    const submitBtn = form.querySelector('button[type="submit"], input[type="submit"]');
    if (!submitBtn || submitBtn.disabled) return;

    if (!submitBtn.dataset.originalHtml) {
      submitBtn.dataset.originalHtml = submitBtn.innerHTML;
    }
    submitBtn.disabled = true;
    submitBtn.setAttribute("aria-busy", "true");
    if (submitBtn.tagName === "BUTTON") {
      submitBtn.innerHTML =
        '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>Đang xử lý...';
    } else {
      submitBtn.value = "Đang xử lý...";
    }
  }

  // --------------------------------------------------------------------------
  // 3. Modal xác nhận dùng chung (data-confirm-*)
  // --------------------------------------------------------------------------
  function initConfirmModal() {
    const modalEl = document.getElementById("bmConfirmModal");
    if (!modalEl || !window.bootstrap || !window.bootstrap.Modal) return;

    const bsModal = window.bootstrap.Modal.getOrCreateInstance(modalEl);
    const titleEl = document.getElementById("bmConfirmModalTitle");
    const msgEl = document.getElementById("bmConfirmModalMessage");
    const submitBtn = document.getElementById("bmConfirmModalSubmit");

    let pendingAction = null;

    function openConfirmFor(sourceEl, actionCallback) {
      const title = sourceEl.getAttribute("data-confirm-title") || "Xác nhận thao tác";
      const message =
        sourceEl.getAttribute("data-confirm-message") ||
        "Bạn có chắc chắn muốn thực hiện thao tác này?";
      const btnText = sourceEl.getAttribute("data-confirm-btn") || "Xác nhận";
      const variant = sourceEl.getAttribute("data-confirm-variant") || "primary";

      titleEl.textContent = title;
      msgEl.textContent = message;
      submitBtn.textContent = btnText;
      submitBtn.className = "btn btn-sm btn-" + variant;

      pendingAction = actionCallback;
      bsModal.show();
    }

    submitBtn.addEventListener("click", function () {
      const action = pendingAction;
      pendingAction = null;
      bsModal.hide();
      if (typeof action === "function") {
        action();
      }
    });

    modalEl.addEventListener("hidden.bs.modal", function () {
      pendingAction = null;
    });

    document.addEventListener("submit", function (e) {
      const form = e.target;
      if (!(form instanceof HTMLFormElement)) return;

      if (form.dataset.bmConfirmed === "true") {
        delete form.dataset.bmConfirmed;
        if (form.hasAttribute("data-bypass-dirty") || (form.getAttribute("action") || "").includes("/logout")) {
          dirtyForms.clear();
        } else {
          dirtyForms.delete(form);
        }
        applySubmitLoading(form);
        return;
      }

      if (form.hasAttribute("data-confirm-message")) {
        e.preventDefault();
        openConfirmFor(form, function () {
          form.dataset.bmConfirmed = "true";
          if (form.hasAttribute("data-bypass-dirty") || (form.getAttribute("action") || "").includes("/logout")) {
            dirtyForms.clear();
          }
          if (typeof form.requestSubmit === "function") {
            form.requestSubmit();
          } else {
            dirtyForms.delete(form);
            applySubmitLoading(form);
            form.submit();
          }
        });
        return;
      }

      if (form.checkValidity()) {
        dirtyForms.delete(form);
        applySubmitLoading(form);
      }
    });

    document.addEventListener("click", function (e) {
      const trigger = e.target.closest("[data-confirm-message]");
      if (!trigger || trigger instanceof HTMLFormElement) return;
      if (trigger.closest("form[data-confirm-message]")) return;

      const targetFormId = trigger.getAttribute("data-confirm-form");
      const href = trigger.getAttribute("href");

      if (targetFormId || (href && href !== "#")) {
        e.preventDefault();
        openConfirmFor(trigger, function () {
          if (targetFormId) {
            const targetForm = document.getElementById(targetFormId);
            if (targetForm) {
              targetForm.dataset.bmConfirmed = "true";
              targetForm.submit();
            }
          } else if (href) {
            window.location.href = href;
          }
        });
      }
    });
  }

  // --------------------------------------------------------------------------
  // 4. Cảnh báo rời trang khi biểu mẫu (.track-dirty) có thay đổi chưa lưu
  // --------------------------------------------------------------------------
  function initDirtyForms() {
    document.querySelectorAll("form.track-dirty").forEach(function (form) {
      const markDirty = function () {
        dirtyForms.add(form);
      };
      form.addEventListener("input", markDirty);
      form.addEventListener("change", markDirty);
      form.querySelectorAll("[data-reset-dirty]").forEach(function (btn) {
        btn.addEventListener("click", function () {
          dirtyForms.delete(form);
        });
      });
    });

    window.addEventListener("beforeunload", function (e) {
      if (dirtyForms.size > 0) {
        e.preventDefault();
        e.returnValue = "";
      }
    });
  }

  // --------------------------------------------------------------------------
  // 5. Topbar Hover Dropdown Click/Touch Fallback
  // --------------------------------------------------------------------------
  function initTopbarDropdowns() {
    const wraps = Array.from(document.querySelectorAll(".bm-dd-wrap"));
    if (!wraps.length) return;

    function positionPanel(wrap) {
      const trigger = wrap.querySelector(".bm-dd-trigger");
      const panel = wrap.querySelector(".bm-dd-panel");
      if (!trigger || !panel || window.innerWidth < 992) return;

      const triggerRect = trigger.getBoundingClientRect();
      const maxLeft = window.innerWidth - panel.offsetWidth - 8;
      panel.style.left = Math.max(8, Math.min(triggerRect.left, maxLeft)) + "px";
      panel.style.top = triggerRect.bottom + "px";
    }

    function repositionVisiblePanels() {
      wraps.forEach(function (wrap) {
        if (wrap.matches(":hover, :focus-within") || wrap.classList.contains("is-open")) {
          positionPanel(wrap);
        }
      });
    }

    wraps.forEach(function (wrap) {
      const trigger = wrap.querySelector(".bm-dd-trigger");
      if (!trigger) return;
      wrap.addEventListener("pointerenter", function () {
        positionPanel(wrap);
      });
      wrap.addEventListener("focusin", function () {
        positionPanel(wrap);
      });
      trigger.addEventListener("click", function (e) {
        e.stopPropagation();
        const isOpen = wrap.classList.contains("is-open");
        wraps.forEach(function (w) {
          w.classList.remove("is-open");
          const t = w.querySelector(".bm-dd-trigger");
          if (t) t.setAttribute("aria-expanded", "false");
        });
        if (!isOpen) {
          wrap.classList.add("is-open");
          trigger.setAttribute("aria-expanded", "true");
          positionPanel(wrap);
        }
      });
    });

    window.addEventListener("resize", repositionVisiblePanels);
    window.addEventListener("scroll", repositionVisiblePanels, true);

    document.addEventListener("click", function () {
      wraps.forEach(function (w) {
        w.classList.remove("is-open");
        const t = w.querySelector(".bm-dd-trigger");
        if (t) t.setAttribute("aria-expanded", "false");
      });
    });
  }

  // --------------------------------------------------------------------------
  // 6. Global Command Palette (Ctrl + K)
  // --------------------------------------------------------------------------
  function normalizeVi(str) {
    return String(str || "")
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/đ/g, "d")
      .replace(/Đ/g, "D")
      .toLowerCase();
  }

  function initCommandPalette() {
    const overlay = document.getElementById("bmCmdOverlay");
    const input = document.getElementById("bmCmdInput");
    const listEl = document.getElementById("bmCmdList");
    const openBtn = document.getElementById("bmCmdOpenBtn");
    const closeBtn = document.getElementById("bmCmdCloseBtn");
    if (!overlay || !input || !listEl) return;

    const items = [];
    document.querySelectorAll("[data-cmd-item]").forEach(function (el) {
      const titleEl = el.querySelector(".bm-dd-title") || el;
      const title = (titleEl.textContent || "").trim();
      const group = el.getAttribute("data-cmd-group") || "Điều hướng";
      const href = el.getAttribute("href");
      if (title && href) {
        items.push({ title: title, group: group, href: href, norm: normalizeVi(title + " " + group) });
      }
    });

    // Also index apartments if on BQT Dashboard
    const dioramaDataEl = document.getElementById("bmDioramaData");
    if (dioramaDataEl) {
      try {
        const floors = JSON.parse(dioramaDataEl.textContent || "{}");
        Object.keys(floors).forEach(function (fk) {
          (floors[fk] || []).forEach(function (apt) {
            const label = "Căn " + apt.code + (apt.owner ? " — " + apt.owner : " (Trống)");
            items.push({
              title: label,
              group: "Căn hộ Tầng " + apt.floor,
              href: apt.household_url || "/residents/households",
              norm: normalizeVi(label + " tang " + apt.floor),
            });
          });
        });
      } catch (e) {
        // ignore JSON parse errors
      }
    }

    function renderList(query) {
      const q = normalizeVi(query).trim();
      const filtered = q ? items.filter(function (it) { return it.norm.includes(q); }) : items.slice(0, 12);
      if (!filtered.length) {
        listEl.innerHTML = '<div class="text-center text-muted small py-4">Không tìm thấy kết quả phù hợp.</div>';
        return;
      }
      listEl.innerHTML = filtered.slice(0, 14).map(function (it, idx) {
        return (
          '<a class="bm-cmd-item' + (idx === 0 ? " is-selected" : "") + '" href="' + it.href + '">' +
            '<span class="fw-medium">' + it.title + "</span>" +
            '<span class="small text-muted">' + it.group + "</span>" +
          "</a>"
        );
      }).join("");
    }

    function openCmd() {
      overlay.classList.add("is-open");
      input.value = "";
      renderList("");
      setTimeout(function () { input.focus(); }, 20);
    }

    function closeCmd() {
      overlay.classList.remove("is-open");
    }

    if (openBtn) openBtn.addEventListener("click", openCmd);
    if (closeBtn) closeBtn.addEventListener("click", closeCmd);
    overlay.addEventListener("click", function (e) {
      if (e.target === overlay) closeCmd();
    });

    input.addEventListener("input", function () {
      renderList(input.value);
    });

    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") {
        const first = listEl.querySelector(".bm-cmd-item");
        if (first) {
          e.preventDefault();
          window.location.href = first.getAttribute("href");
        }
      }
    });

    document.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (overlay.classList.contains("is-open")) closeCmd();
        else openCmd();
      } else if (e.key === "Escape" && overlay.classList.contains("is-open")) {
        closeCmd();
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    initToasts();
    initConfirmModal();
    initDirtyForms();
    initTopbarDropdowns();
    initCommandPalette();
  });

  window.BlueMoon = {
    getCsrfToken: getCsrfToken,
    formatVND: formatVND,
    printReport: printReport,
    fetchJSON: fetchJSON,
    showToast: showToast,
  };
})();
