/**
 * BlueMoon v1.0 — Tiện ích JavaScript thuần (Vanilla JS) chuẩn UI/UX dùng chung.
 * Gồm: Toast Notification, Modal xác nhận dùng chung (data-confirm-*),
 * chống bấm đúp submit form (spinner), cảnh báo rời trang (.track-dirty) & CSRF helper.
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
  // 1. Toast Notification (success/info tự ẩn 4s có tạm dừng khi hover;
  //    warning/danger giữ lại tới khi người dùng bấm đóng)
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

    // Hỗ trợ form[data-confirm-message]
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

    // Hỗ trợ nút/link ngoài form có data-confirm-message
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

  document.addEventListener("DOMContentLoaded", function () {
    initToasts();
    initConfirmModal();
    initDirtyForms();
  });

  window.BlueMoon = {
    getCsrfToken: getCsrfToken,
    formatVND: formatVND,
    printReport: printReport,
    fetchJSON: fetchJSON,
    showToast: showToast,
  };
})();
