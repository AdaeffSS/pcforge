// Страница «Моя сборка»: таблица слотов, итоговая стоимость и проверка совместимости.

const BASE_SYSTEM_POWER = 100; // плата, память, накопители, вентиляторы, Вт

const rowsContainer = document.getElementById("build-rows");
const totalElement = document.getElementById("build-total");
const countElement = document.getElementById("build-count");
const powerElement = document.getElementById("build-power");
const currencyElement = document.getElementById("build-currency");
const checksList = document.getElementById("build-checks");
const buildStatus = document.getElementById("build-status");
const saveForm = document.getElementById("save-build-form");
const saveResult = document.getElementById("save-build-result");
const saveButton = saveForm.querySelector('button[type="submit"]');
const saveRules = { title: requiredText("Название сборки", 2) };
let build = {};
let loadVersion = 0;
let pricesVerified = false;
let saving = false;

function createSlotRow(slot, item) {
  const row = document.createElement("tr");
  const header = document.createElement("th");
  header.scope = "row";
  header.textContent = slot.title;
  row.append(header);

  if (!item) {
    const cell = document.createElement("td");
    cell.colSpan = 3;
    cell.className = "empty-slot";
    cell.innerHTML = `не выбрано — <a href="catalog.html?category=${slot.category}">выбрать в каталоге</a>`;
    row.append(cell);
    return row;
  }

  const nameCell = document.createElement("td");
  const link = document.createElement("a");
  link.href = `product.html?id=${item.id}`;
  link.textContent = item.name;
  nameCell.append(link);

  const priceCell = document.createElement("td");
  priceCell.textContent = formatRub(item.price);

  const actionCell = document.createElement("td");
  const removeButton = document.createElement("button");
  removeButton.type = "button";
  removeButton.className = "btn btn-small btn-danger";
  removeButton.textContent = "Убрать";
  removeButton.setAttribute("aria-label", `Убрать из сборки: ${item.name}`);
  removeButton.addEventListener("click", () => {
    delete build[slot.category];
    saveBuild(build);
    renderBuild();
  });
  actionCell.append(removeButton);

  row.append(nameCell, priceCell, actionCell);
  return row;
}

function motherboardFitsCase(caseFormFactor, boardFormFactor) {
  return caseFormFactor === "ATX" || boardFormFactor === "mATX";
}

function systemPower(cpuPower, gpuPower, hasAnyPart) {
  return hasAnyPart ? (cpuPower ?? 0) + (gpuPower ?? 0) + BASE_SYSTEM_POWER : 0;
}

function psuStatus(cpuPower, gpuPower, hasAnyPart, psuPower) {
  const need = systemPower(cpuPower, gpuPower, hasAnyPart);
  if (psuPower < need) return "error";
  if (psuPower * 10 < need * 13) return "warn";
  return "ok";
}

function estimatePower(build) {
  return systemPower(build.cpu?.power, build.gpu?.power, countBuildItems(build) > 0);
}

// Возвращает список проверок: { level: "ok" | "warn" | "error", text }
function checkCompatibility(build) {
  const checks = [];
  const { cpu, motherboard, ram, gpu, psu, cooler } = build;
  const pcCase = build.case;

  if (cpu?.socket && motherboard?.socket) {
    checks.push(cpu.socket === motherboard.socket
      ? { level: "ok", text: `Сокет совпадает: ${cpu.socket}` }
      : { level: "error",
          text: `Сокет не совпадает: ${cpu.socket} и ` +
                `${motherboard.socket}` });
  }
  if (ram?.ramType && motherboard?.ramType) {
    checks.push(ram.ramType === motherboard.ramType
      ? { level: "ok", text: `Тип памяти: ${ram.ramType}` }
      : { level: "error",
          text: `Плата поддерживает ${motherboard.ramType}, ` +
                `а выбрана память ${ram.ramType}` });
  }
  if (motherboard?.formFactor && pcCase?.formFactor) {
    const fits = motherboardFitsCase(pcCase.formFactor, motherboard.formFactor);
    checks.push(fits
      ? { level: "ok", text: `Плата ${motherboard.formFactor} помещается в корпус ${pcCase.formFactor}` }
      : { level: "error", text: `Плата ${motherboard.formFactor} не поместится в корпус ${pcCase.formFactor}` });
  }
  if (gpu?.gpuLength != null && pcCase?.gpuLength != null) {
    checks.push(gpu.gpuLength <= pcCase.gpuLength
      ? { level: "ok", text: `Видеокарта ${gpu.gpuLength} мм помещается в корпус (до ${pcCase.gpuLength} мм)` }
      : { level: "error", text: `Видеокарта ${gpu.gpuLength} мм длиннее допустимых ${pcCase.gpuLength} мм` });
  }
  if (psu?.power != null) {
    const need = estimatePower(build);
    const level = psuStatus(cpu?.power, gpu?.power, true, psu.power);
    if (level === "error") {
      checks.push({ level: "error", text: `Блок питания ${psu.power} Вт слабее потребления ≈ ${need} Вт` });
    } else if (level === "warn") {
      checks.push({ level: "warn", text: `Блок питания ${psu.power} Вт — запас меньше 30 % (нужно ≈ ${need} Вт)` });
    } else {
      checks.push({ level: "ok", text: `Блок питания ${psu.power} Вт при потреблении ≈ ${need} Вт` });
    }
  }
  if (cpu?.power != null && cooler?.power != null) {
    checks.push(cooler.power >= cpu.power
      ? { level: "ok", text: `Кулер рассеивает до ${cooler.power} Вт — хватит для процессора` }
      : { level: "warn", text: `Кулер (${cooler.power} Вт) слабее тепловыделения процессора (${cpu.power} Вт)` });
  }

  const missing = BUILD_SLOTS.filter((slot) => !build[slot.category]).map((slot) => slot.title.toLowerCase());
  if (missing.length > 0) {
    checks.push({ level: "warn", text: `Не выбрано: ${missing.join(", ")}` });
  }
  return checks;
}

function renderChecks(checks) {
  checksList.replaceChildren(
    ...checks.map((check) => {
      const li = document.createElement("li");
      li.className = check.level === "ok" ? "" : `is-${check.level}`;
      li.textContent = check.text;
      return li;
    })
  );
}

function renderBuild() {
  rowsContainer.replaceChildren(...BUILD_SLOTS.map((slot) => createSlotRow(slot, build[slot.category])));

  const total = Object.values(build).reduce((sum, item) => sum + item.price, 0);
  totalElement.textContent = pricesVerified ? formatRub(total) : "—";
  countElement.textContent = pricesVerified ? `${countBuildItems(build)} из ${BUILD_SLOTS.length}` : "—";
  powerElement.textContent = pricesVerified ? `≈ ${estimatePower(build)} Вт` : "—";
  renderChecks(pricesVerified ? checkCompatibility(build) : []);

  if (pricesVerified && total > 0) {
    const rateText = document.createElement("span");
    currencyElement.replaceChildren(rateText);
    renderCurrency(rateText, total);
  } else {
    currencyElement.textContent = "—";
  }
  saveButton.disabled = saving || !pricesVerified;
  updateBuildCounter();
}

async function refreshBuild() {
  const version = ++loadVersion;
  const ids = [...new Set(Object.values(loadBuild()).map((item) => item.id))];
  build = {};
  pricesVerified = false;
  buildStatus.textContent = ids.length ? "Проверяем цены по каталогу…" : "";
  renderBuild();
  try {
    const verified = await fetchBuildByIds(ids);
    if (version !== loadVersion) return;
    if (Object.keys(verified).length !== ids.length) {
      buildStatus.textContent = "Позиции, которых больше нет в каталоге, исключены из сборки.";
    } else {
      buildStatus.textContent = "";
    }
    build = verified;
    pricesVerified = true;
  } catch (error) {
    if (version !== loadVersion) return;
    buildStatus.textContent = `Не удалось сверить цены. Обновите страницу для повторной попытки. ${error.message}`;
  }
  renderBuild();
}

document.getElementById("clear-build").addEventListener("click", () => {
  clearBuild();
  refreshBuild();
});

window.addEventListener("storage", (event) => {
  if (event.key === BUILD_STORAGE_KEY || event.key === null) refreshBuild();
});
window.addEventListener("pageshow", (event) => {
  if (event.persisted) refreshBuild();
});

refreshBuild();
apiRequest("/api/auth/me").then(() => { saveForm.hidden = false; }).catch(() => null);

saveForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (saving || !pricesVerified) return;
  saveResult.hidden = true;
  if (countBuildItems(build) === 0) {
    saveResult.className = "form-result is-error";
    saveResult.textContent = "Сборка пуста — добавьте комплектующие из каталога.";
    saveResult.hidden = false;
    return;
  }
  if (!validateForm(saveForm, saveRules)) {
    return;
  }
  const errors = checkCompatibility(build).filter((check) => check.level === "error");
  if (errors.length) {
    saveResult.className = "form-result is-error";
    saveResult.textContent = `Исправьте несовместимость перед сохранением. ${errors.map((error) => error.text).join(". ")}`;
    saveResult.hidden = false;
    return;
  }
  saving = true;
  saveButton.disabled = true;
  try {
    const saved = await apiRequest("/api/builds", {
      method: "POST",
      body: {
        title: saveForm.elements.title.value.trim(),
        component_ids: Object.values(build).map((item) => item.id),
      },
    });
    saveResult.className = "form-result";
    saveResult.innerHTML = `Сборка «<span></span>» сохранена. <a href="account.html">Открыть кабинет</a>`;
    saveResult.querySelector("span").textContent = saved.title;
    saveForm.reset();
  } catch (error) {
    saveResult.className = "form-result is-error";
    if (error.status === 401) {
      saveResult.innerHTML = 'Чтобы сохранить сборку, <a href="account.html">войдите или зарегистрируйтесь</a>.';
    } else {
      saveResult.textContent = error.message;
    }
  } finally {
    saving = false;
    saveButton.disabled = !pricesVerified;
  }
  saveResult.hidden = false;
});
