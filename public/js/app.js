document.querySelectorAll("[data-fragment-token]").forEach((input) => {
  const token = new URLSearchParams(window.location.hash.slice(1)).get(
    input.dataset.fragmentToken,
  );
  if (token) {
    input.value = token;
    window.history.replaceState(
      null,
      document.title,
      window.location.pathname + window.location.search,
    );
  }
});

document.querySelectorAll(".navbar-nav .nav-link").forEach((link) => {
  link.addEventListener("click", () => {
    const navigation = document.querySelector(".navbar-collapse.show");
    if (navigation && window.bootstrap) {
      window.bootstrap.Collapse.getOrCreateInstance(navigation).hide();
    }
  });
});

document.querySelectorAll("[data-password-toggle]").forEach((toggle) => {
  toggle.addEventListener("click", () => {
    const input = document.getElementById(toggle.getAttribute("aria-controls"));
    if (!input) {
      return;
    }

    const showPassword = input.type === "password";
    input.type = showPassword ? "text" : "password";
    toggle.setAttribute("aria-pressed", String(showPassword));
    toggle.setAttribute("aria-label", showPassword ? "Hide password" : "Show password");
    toggle.classList.toggle("is-visible", showPassword);
  });
});
