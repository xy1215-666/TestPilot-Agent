const paths = {
  home: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  cases: "M3 6h7l2 2h9v12H3zM3 11h18",
  plan: "M4 5h6v5H4zM14 14h6v5h-6zM7 10v6h7M10 7h7v4m-3-3 3 3 3-3",
  feedback: "M3 5q0-2 2-2h14q2 0 2 2v11q0 2-2 2H9l-5 3v-3H3zM8 9h8m-8 4h5",
  exam: "M8 5H5v16h14V5h-3M9 3h6v4H9zM8 13l3 3 5-5",
  profiles:
    "M13 21v-2a5 5 0 0 0-5-5H7a5 5 0 0 0-5 5v2M8 3a4 4 0 1 0 .01 0M16 4a4 4 0 0 1 0 7m1 4q5 0 5 6",
  review: "M5 3h14v18H5zM8 8h8M8 12h8M8 16h5",
  report: "M4 3v17h17M9 15V9m5 6V5m5 10v-4",
  inbox: "M3 17h18l-2-3V9a7 7 0 0 0-14 0v5zM10 21h4",
  tasks: "M3 6l2 2 3-4m3 2h10M3 13l2 2 3-4m3 2h10M4 20h3m4 0h10",
  check: "M21 12a9 9 0 1 1-9-9q3 0 5 1M8 11l4 4 9-10",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  logout: "M10 4H4v16h6m-1-8h12m-5-5 5 5-5 5",
  menu: "M3 6h18M3 12h18M3 18h18",
  plus: "M12 5v14M5 12h14",
  x: "M6 6l12 12M6 18 18 6",
  arrow: "M5 12h14m-6-6 6 6-6 6",
  search: "M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0M16 16l5 5",
  layers: "M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5",
};
function icon(k) {
  return `<svg class="ico" aria-hidden="true" viewBox="0 0 24 24"><path d="${paths[k]}"/></svg>`;
}
function brandNav() {
  const groups = role === "mentor"
    ? [["工作空间", "home", "cases", "profiles", "plan", "feedback"]]
    : [["个人空间", "tasks", "exam", "profiles"]];
  $("nav").innerHTML = groups
    .map(
      ([group, ...keys]) =>
        `<small>${group}</small>` +
        keys
          .map(
            (k) =>
              `<button id="nav-${k}">${icon(k)}<span>${menu[k]}</span></button>`,
          )
          .join(""),
    )
    .join("");
  $("avatar").textContent = me.slice(0, 1).toUpperCase();
  $("roleLabel").textContent = me;
  $("logout").innerHTML = icon("logout");
  $("toggle").innerHTML = icon("menu");
  $("bell").innerHTML = icon("inbox");
  $("toggle").onclick = () => document.body.classList.toggle("expanded");
  $("shade").onclick = () => document.body.classList.remove("expanded");
  $("bell").onclick = () => show("inbox");
}
const pill = (label, style = "") =>
  `<span class="pill ${style}">${esc(label)}</span>`;
function cards(data, keys) {
  return `<div class="grid">${Object.entries(data)
    .map(
      ([k, v], i) =>
        `<div class="card hue${i}"><i>${icon(keys[i])}</i><div><span>${k}</span><strong>${v}</strong></div></div>`,
    )
    .join("")}</div>`;
}
function panel(title, link, action, body) {
  return `<section class="box"><div class="heading"><h2>${title}</h2><button class="link" data-go="${action}">${link} ${icon("arrow")}</button></div>${body}</section>`;
}
function distribution(total, parts) {
  let offset = 0;
  const slices = parts.map(([k, n, color]) => {
    const start = offset;
    offset += total ? (n / total) * 100 : 0;
    return `${color} ${start}% ${offset}%`;
  });
  return `<div class="distribution"><div class="ring" style="background:${total ? "conic-gradient(" + slices.join(",") + ")" : "#edf1fa"}"><div><strong>${total ? Math.round((100 * parts[0][1]) / total) : 0}<small>%</small></strong>完成率</div></div><div class="legend">${parts.map(([k, n, color]) => `<div><i style="background:${color}"></i>${k}<b>${n}</b></div>`).join("")}</div></div>`;
}
async function home() {
  const [summary, all, assignments, requests] = await Promise.all([
    rid ? api(rel() + "/summary") : { total: 0, completed: 0, people: [] },
    rid ? items(rel() + "/cases") : [],
    rid ? items(rel() + "/assignments") : [],
    items("/feedback"),
  ]);
  const total = all.length,
    done = summary.completed,
    active = assignments.filter((a) => a.status === "in_progress").length,
    pending = summary.total - done - active;
  const parts = [
    ["已完成", done, "#13b39a"],
    ["待执行", pending, "#4268fa"],
    ["进行中", active, "#ffae44"],
    ["未分配", total - summary.total, "#dce3f4"],
  ];
  const quick = [
    ["cases", "导入用例"],
    ["plan", "智能分配"],
    ["exam", "发布测评"],
    ["profiles", "管理学生"],
  ];
  const feedbacks = requests
    .slice(0, 3)
    .map(
      (f) =>
        `<button data-go="feedback" class="ticket"><b>${esc(name(f.tester_id))} · ${esc(f.caswid)}</b><span>${esc(f.reason)}</span></button>`,
    )
    .join("");
  $("actions").insertAdjacentHTML(
    "beforeend",
    `<button class="primary" id="newRelease">${icon("plus")}新建版本</button>`,
  );
  on("newRelease", async () => {
    await show("cases");
    if (V.querySelector(".setup")?.hidden) $("setupToggle").click();
    $("file")?.focus();
  });
  V.innerHTML =
    cards(
      {
        版本用例: total,
        已完成: done,
        待完成: summary.total - done,
        全队待处理反馈: requests.length,
      },
      ["layers", "check", "clock", "feedback"],
    ) +
    `<div class="dash">${panel("团队执行进度", "查看报告", "report", summary.people.length ? progress(summary) : '<div class="empty-state">暂无已发布任务<br><button class="primary" data-go="plan">前往分配审核</button></div>')}
 ${panel("用例状态", "查看分配", "plan", distribution(total, parts))}
 ${panel("待处理反馈", "全部反馈", "feedback", feedbacks || `<div class="clear">${icon("check")}暂无待处理反馈</div>`)}
 ${box("快捷操作", '<div class="quick">' + quick.map(([key, label], i) => `<button data-go="${key}" class="hue${i}"><i>${icon(key)}</i>${label}</button>`).join("") + "</div>")}</div>`;
  V.querySelectorAll("[data-go]").forEach(
    (b) =>
      (b.onclick = () =>
        b.dataset.go === "cases"
          ? $("newRelease").click()
          : show(b.dataset.go)),
  );
}
function progress(s) {
  return table(
    "执行人 任务数 已完成 完成进度",
    s.people.map((p, i) => {
      const percent = p.assigned ? Math.round((p.completed / p.assigned) * 100) : 0;
      return [
        `<span class="user hue${i % 4}"><i>${esc(p.name.slice(-1))}</i>${esc(p.name)}</span>`,
        p.assigned,
        p.completed,
        `<div class="bar"><progress value="${p.completed}" max="${p.assigned || 1}"></progress>${percent}%</div>`,
      ];
    }),
  );
}
function openDrawer(title) {
  const edit = $("edit");
  const dlg = document.createElement("dialog");
  dlg.className = "drawer";
  dlg.innerHTML = `<div class="heading"><h2>${esc(title)}</h2><button aria-label="关闭" id="closeDrawer">${icon("x")}</button></div>`;
  edit.before(dlg);
  dlg.append(edit);
  dlg.insertAdjacentHTML(
    "beforeend",
    '<p class="drawerTip" role="status"></p>',
  );
  dlg.onclose = () => {
    dlg.before(edit);
    edit.replaceChildren();
    dlg.remove();
  };
  $("closeDrawer").onclick = () => dlg.close();
  dlg.onclick = (e) => {
    if (e.target === dlg && e.clientX < dlg.getBoundingClientRect().left)
      dlg.close();
  };
  dlg.showModal();
}
function search() {
  const field = $("search");
  const wrap = field.closest(".box").querySelector(".table-wrap");
  if (!wrap) return;
  const rows = [...wrap.querySelectorAll("tbody tr")];
  const pick = $("pick"),
    col = 1;
  if (pick)
    pick.innerHTML =
      opt(
        "",
        "全部" +
          (page === "plan" ? "执行人" : page === "tasks" ? "版本" : "模块"),
      ) +
      [...new Set(rows.map((r) => r.cells[col]?.textContent).filter(Boolean))]
        .map((v) => opt(v, v))
        .join("");
  function update() {
    if (page === "tasks")
      sessionStorage.setItem(
        "task-" + me,
        JSON.stringify({
          q: field.value,
          p: pick?.value,
          s: $("statusPick")?.value,
        }),
      );
    let n = 0;
    rows.forEach((r) => {
      const match =
        (!pick?.value || r.cells[col].textContent === pick.value) &&
        (!$("statusPick")?.value || r.dataset.status === $("statusPick").value);
      r.hidden =
        !match ||
        !r.textContent.toLowerCase().includes(field.value.trim().toLowerCase());
      if (!r.hidden) n++;
    });
    if (!field.closest("#draft") || document.activeElement === field)
      wrap.scrollTop = 0;
    let output = wrap.nextElementSibling;
    if (!output?.classList.contains("matches")) {
      output = document.createElement("small");
      output.className = "matches";
      wrap.after(output);
    }
    output.textContent = n
      ? "共 " + n + " 条"
      : "没有匹配的记录，请调整筛选条件";
  }
  if (page === "tasks") {
    const memo = JSON.parse(sessionStorage.getItem("task-" + me) || "{}");
    field.value = memo.q || "";
    if (pick) pick.value = memo.p || "";
    $("statusPick").value = memo.s || "";
  }
  field.oninput = update;
  if (pick) pick.onchange = update;
  if ($("statusPick")) $("statusPick").onchange = update;
  update();
}

function sectionNav(key) {
  const sections = role === "mentor"
    ? [
        { cases: "版本与用例", report: "执行报告", review: "版本复盘" },
        { profiles: "学生与画像", exam: "能力测评" },
      ]
    : [{ tasks: "任务列表", feedback: "反馈记录" }];
  const tabs = sections.find((group) => Object.hasOwn(group, key));
  const parent = tabs ? Object.keys(tabs)[0] : key;
  $("pageTitle").textContent = menu[parent];
  $("crumb").textContent = tabs ? menu[parent] + " / " + tabs[key] : menu[key];
  document.querySelectorAll("#nav button").forEach((b) =>
    b.classList.toggle("active", b.id === "nav-" + parent),
  );
  const bar = $("sections");
  bar.hidden = !tabs;
  bar.innerHTML = Object.entries(tabs || {}).map(([id, label]) =>
    `<button data-section="${id}" aria-pressed="${id === key}">${label}</button>`,
  ).join("");
  for (const button of bar.children)
    button.onclick = () => show(button.dataset.section);
}
