// Личный кабинет: вход, регистрация, профиль и сохранённые сборки.

const authBlock = document.getElementById("auth-block");
const profileBlock = document.getElementById("profile-block");
const loginForm = document.getElementById("login-form");
const registerForm = document.getElementById("register-form");
const myBuilds = document.getElementById("my-builds");

const passwordForm = document.getElementById("password-form");
const logoutButton = document.getElementById("logout-btn");
let sessionAction = false;
let profileVersion = 0;

function newPasswordRule(value) {
  if (value !== value.trim()) return "Уберите пробелы в начале и конце пароля";
  if ([...value].length < 8) return "Пароль должен быть не короче 8 символов";
  if ([...value].length > 64 || new TextEncoder().encode(value).length > 72) return "Пароль слишком длинный";
  if (!/\p{Nd}/u.test(value) || !/\p{L}/u.test(value)) return "Пароль должен содержать буквы и цифры";
  return "";
}

const loginRules = {
  email: emailRule,
  password: (value) => (value ? "" : "Введите пароль"),
};

const registerRules = {
  full_name: (value) => {
    if (!value) return "Заполните поле «Фамилия Имя Отчество»";
    if (value.trim().split(/\s+/).length < 2) return "Укажите фамилию, имя и отчество через пробел";
    return "";
  },
  email: emailRule,
  password: newPasswordRule,
};

const passwordRules = {
  current_password: loginRules.password,
  new_password: newPasswordRule,
};

enableLiveValidation(passwordForm, passwordRules);
enableLiveValidation(loginForm, loginRules);
enableLiveValidation(registerForm, registerRules);

function showFormMessage(element, message) {
  element.textContent = message;
  element.hidden = false;
}

function formatDate(value) {
  // SQLite хранит время в UTC в виде "2026-11-01 12:00:00"
  return new Date(value.replace(" ", "T") + "Z").toLocaleString("ru-RU", {
    day: "numeric", month: "long", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

function createBuildItem(build) {
  const li = document.createElement("li");
  li.innerHTML = `
    <div class="build-head">
      <h3></h3>
      <span class="price">${formatRub(build.total_price)}</span>
    </div>
    <p class="field-hint"></p>
    <ul></ul>
    <button class="btn btn-small btn-outline" type="button" data-open>Открыть в сборке</button>
    <button class="btn btn-small btn-danger" type="button" data-delete>Удалить</button>
    <details>
      <summary>Переименовать</summary>
      <form class="rename-build">
        <label>Название сборки <input name="title" minlength="2" maxlength="60" required></label>
        <button class="btn btn-small" type="submit">Сохранить название</button>
      </form>
    </details>
    <p class="form-result is-error" role="status" hidden></p>`;
  li.querySelector("h3").textContent = build.title;
  li.querySelector(".field-hint").textContent = `Сохранена ${formatDate(build.created_at)}`;
  li.querySelector("ul").replaceChildren(
    ...build.items.map((item) => {
      const row = document.createElement("li");
      row.textContent = `${item.category_name}: ${item.name} — ${formatRub(item.price)}`;
      return row;
    })
  );
  const result = li.querySelector('[role="status"]');
  const openButton = li.querySelector("[data-open]");
  openButton.addEventListener("click", async () => {
    const version = profileVersion;
    openButton.disabled = true;
    result.hidden = true;
    try {
      const draft = await fetchBuildByIds(build.items.map((item) => item.id));
      if (version !== profileVersion || sessionAction) return;
      if (countBuildItems(draft) !== build.items.length) {
        throw new Error("Часть комплектующих недоступна в каталоге.");
      }
      saveBuild(draft);
      location.href = "build.html";
    } catch (error) {
      showFormMessage(result, error.message);
    } finally {
      openButton.disabled = false;
    }
  });

  const renameForm = li.querySelector(".rename-build");
  const renameButton = renameForm.querySelector("button");
  renameForm.elements.title.value = build.title;
  renameForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (renameButton.disabled) return;
    renameButton.disabled = true;
    result.hidden = true;
    try {
      const updated = await apiRequest(`/api/builds/${build.id}`, {
        method: "PATCH",
        body: { title: renameForm.elements.title.value.trim() },
      });
      li.querySelector("h3").textContent = updated.title;
      renameForm.elements.title.value = updated.title;
      renameForm.closest("details").open = false;
    } catch (error) {
      showFormMessage(result, error.message);
    } finally {
      renameButton.disabled = false;
    }
  });

  const deleteButton = li.querySelector("[data-delete]");
  deleteButton.addEventListener("click", async () => {
    deleteButton.disabled = true;
    result.hidden = true;
    try {
      await apiRequest(`/api/builds/${build.id}`, { method: "DELETE" });
      li.remove();
      if (!myBuilds.children.length) renderBuilds([]);
    } catch (error) {
      showFormMessage(result, error.message);
      deleteButton.disabled = false;
    }
  });
  return li;
}

function alertBuildsError(message) {
  const li = document.createElement("li");
  li.className = "status-error";
  li.textContent = message;
  myBuilds.prepend(li);
}

function renderBuilds(builds) {
  if (builds.length === 0) {
    myBuilds.innerHTML = '<li>Сохранённых сборок пока нет. Соберите компьютер на странице <a href="build.html">«Моя сборка»</a> и нажмите «Сохранить в кабинете».</li>';
    return;
  }
  myBuilds.replaceChildren(...builds.map(createBuildItem));
}

async function showProfile(user) {
  const version = ++profileVersion;
  authBlock.hidden = true;
  profileBlock.hidden = false;
  document.getElementById("profile-name").textContent = user.name;
  document.getElementById("profile-email").textContent = user.email;
  document.getElementById("profile-full-name").textContent = user.full_name || "не указано";
  document.getElementById("profile-created").textContent = formatDate(user.created_at);

  myBuilds.innerHTML = '<li class="status-loading">Загружаем сборки…</li>';
  try {
    const builds = await apiRequest("/api/builds");
    if (version === profileVersion) renderBuilds(builds);
  } catch (error) {
    if (version !== profileVersion) return;
    myBuilds.innerHTML = "";
    alertBuildsError(error.message);
  }
}

function setAuthMode(mode) {
  document.getElementById("login-panel").hidden = mode !== "login";
  document.getElementById("register-panel").hidden = mode !== "register";
}

authBlock.querySelectorAll("[data-auth-mode]").forEach((button) => {
  button.addEventListener("click", () => setAuthMode(button.dataset.authMode));
});

function showAuthForms() {
  setAuthMode("login");
  authBlock.hidden = false;
  profileBlock.hidden = true;
}

loginForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = document.getElementById("login-result");
  result.hidden = true;
  result.className = "form-result is-error";
  if (!validateForm(loginForm, loginRules)) return;
  try {
    const user = await apiRequest("/api/auth/login", {
      method: "POST",
      body: { email: loginForm.elements.email.value.trim(), password: loginForm.elements.password.value },
    });
    loginForm.reset();
    showProfile(user);
  } catch (error) {
    showFormMessage(result, error.message);
  }
});

registerForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const result = document.getElementById("register-result");
  result.hidden = true;
  result.className = "form-result is-error";
  if (!validateForm(registerForm, registerRules)) return;
  try {
    const created = await apiRequest("/api/auth/register", {
      method: "POST",
      body: {
        full_name: registerForm.elements.full_name.value.trim(),
        email: registerForm.elements.email.value.trim(),
        password: registerForm.elements.password.value,
      },
    });
    registerForm.reset();
    result.className = "form-result";
    showFormMessage(result, created.message);
  } catch (error) {
    showFormMessage(result, error.message);
  }
});

const passwordButton = passwordForm.querySelector('button[type="submit"]');
const logoutResult = document.getElementById("logout-result");
const passwordResult = document.getElementById("password-result");

async function endSession(path, body, result, message) {
  if (sessionAction) return;
  sessionAction = true;
  logoutButton.disabled = true;
  passwordButton.disabled = true;
  logoutResult.hidden = true;
  passwordResult.hidden = true;
  try {
    await apiRequest(path, { method: "POST", body });
    ++profileVersion;
    clearBuild();
    updateBuildCounter();
    myBuilds.replaceChildren();
    passwordForm.reset();
    showAuthForms();
    const loginResult = document.getElementById("login-result");
    loginResult.className = "form-result";
    showFormMessage(loginResult, message);
  } catch (error) {
    showFormMessage(result, error.message);
  } finally {
    sessionAction = false;
    logoutButton.disabled = false;
    passwordButton.disabled = false;
  }
}

logoutButton.addEventListener("click", () => {
  endSession("/api/auth/logout", undefined, logoutResult, "Вы вышли на всех устройствах.");
});

passwordForm.addEventListener("submit", (event) => {
  event.preventDefault();
  passwordResult.hidden = true;
  if (!validateForm(passwordForm, passwordRules)) return;
  endSession("/api/auth/password", {
    current_password: passwordForm.elements.current_password.value,
    new_password: passwordForm.elements.new_password.value,
  }, passwordResult, "Пароль изменён. Войдите с новым паролем.");
});

// Результат перехода по ссылке подтверждения (?activated=1 или 0)
const activated = new URLSearchParams(location.search).get("activated");
if (activated !== null) {
  const result = document.getElementById("login-result");
  result.className = activated === "1" ? "form-result" : "form-result is-error";
  showFormMessage(result, activated === "1"
    ? "Аккаунт подтверждён, теперь можно войти."
    : "Ссылка подтверждения недействительна или уже использована.");
}

// При открытии страницы узнаём, выполнен ли вход
apiRequest("/api/auth/me").then(showProfile).catch(showAuthForms);
