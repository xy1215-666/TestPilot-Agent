const $ = (id) => document.getElementById(id),
  V = $("views"),
  enc = encodeURIComponent;
const esc = (x) =>
  String(x ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const skills = {
  A01: "需求理解",
  A02: "测试思维",
  A03: "问题分析",
  A04: "技术基础",
  A05: "实际执行",
  A06: "缺陷描述",
};
const labels = {
  release_review: "版本复盘",
  approved: "已通过",
  pending_review: "待审核",
  rejected: "已驳回",
  needs_update: "待补充",
  completed: "已完成",
  assigned: "待执行",
  in_progress: "处理中",
  open: "待处理",
  resolved: "已处理",
  published: "已发布",
  draft: "草稿",
  Unknown: "证据不足",
};
const state = (x) => esc(labels[x] || x);
let role,
  me,
  rid,
  aid,
  tid,
  students = [],
  versions = [],
  page,
  menu,
  timeout,
  token = sessionStorage.tp;
const post = (url, data = {}) => api(url, data);
async function api(url, data, optional = false) {
  const form = data instanceof FormData;
  const r = await fetch(url, {
    method: data === undefined ? "GET" : "POST",
    headers: {
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(!form ? { "Content-Type": "application/json" } : {}),
    },
    body: form ? data : JSON.stringify(data),
  });
  if (optional && r.status === 404) return null;
  if (r.status === 401 && token) {
    Object.keys(sessionStorage)
      .filter((k) => k.startsWith("plan:"))
      .forEach((k) => sessionStorage.removeItem(k));
    sessionStorage.removeItem("tp");
    location.reload();
  }
  if (!r.ok) {
    const d = (await r.json().catch(() => ({}))).detail;
    throw Error(typeof d === "string" ? d : "操作失败，请检查输入或刷新页面");
  }
  if (url.endsWith("/export") || url.endsWith("/download")) return r.blob();
  return r.json();
}
function tell(msg, error = false) {
  const modal = document.querySelector("dialog[open]");
  if (modal) {
    const tip = modal.querySelector(".drawerTip");
    tip.textContent = msg;
    tip.className = "drawerTip " + (error ? "danger" : "");
    return;
  }
  clearTimeout(timeout);
  $("toast").hidden = false;
  $("toast").textContent = msg;
  $("toast").className = error ? "error" : "";
  timeout = setTimeout(() => ($("toast").hidden = true), 5000);
}
function safe(fn) {
  return async (e) => {
    e?.preventDefault();
    const b = e?.currentTarget;
    if (b) b.disabled = true;
    try {
      await fn(e);
    } catch (err) {
      tell(err.message, true);
    } finally {
      if (b) b.disabled = false;
    }
  };
}
const on = (id, fn) => ($(id).onclick = safe(fn));
const btn = (id, t) => `<button class="primary" id="${id}">${t}</button>`;
const box = (title, body) =>
  `<section class="box"><h2>${title}</h2>${body}</section>`;
const row = (...items) => `<div class="row">${items.join("")}</div>`;
const opt = (v, t, current) =>
  `<option value="${esc(v)}" ${String(v) === String(current) ? "selected" : ""}>${esc(t)}</option>`;
const grid = (data) => cards(data, ["layers", "check", "clock", "feedback"]);
const table = (titles, rows) =>
  rows.length
    ? `<div class="table-wrap"><table class="table"><thead><tr>${titles
        .split(" ")
        .map((t) => `<th>${t}</th>`)
        .join(
          "",
        )}</tr></thead><tbody>${rows.map((r) => "<tr>" + r.map((x) => `<td>${x ?? ""}</td>`).join("") + "</tr>").join("")}</tbody></table></div>`
    : '<p class="empty-state">暂无记录</p>';
function radar(dims) {
  const point = (i, r) => [
    180 + Math.sin((i * Math.PI) / 3) * r,
    133 - Math.cos((i * Math.PI) / 3) * r,
  ];
  const polygon = (scale) =>
    Object.keys(skills)
      .map((k, i) => point(i, scale(k)).join(","))
      .join(" ");
  const levels = Object.fromEntries(
    dims.map((d) => [d.dimension, Number(d.level[1]) || 0]),
  );
  return `<svg class="radar" viewBox="0 0 360 266" role="img" aria-label="六维等级，证据不足的维度显示在中心">
 ${[1, 2, 3, 4].map((n) => `<polygon fill="none" stroke="#ccdbea" points="${polygon(() => n * 22)}"/>`).join("")}
 <polygon fill="#296fc638" stroke="#2769b7" stroke-width="2" points="${polygon((k) => levels[k] * 22)}"/>
 ${Object.entries(skills)
   .map(([k, label], i) => {
     const [x, y] = point(i, 115);
     return `<text x="${x}" y="${y + 5}" text-anchor="middle" fill="#334562" font-size="13">${label}</text>`;
   })
   .join("")}</svg>`;
}
const filter =
  '<label class="search">' +
  icon("search") +
  '<input type="search" id="search" placeholder="搜索用例编号、标题或模块"></label>';
const pick = '<select id="pick" aria-label="筛选列表"></select>';
const rel = () => "/releases/" + rid;
const mine = () => "/students/" + enc(me);
const name = (id) => students.find((s) => s.tester_id === id)?.name || id;
const person = (id, list = students) =>
  list.map((s) => opt(s.tester_id, s.name + " · " + s.tester_id, id)).join("");
const stage = () => versions.find((v) => v.id == rid);
const title = (v) => v.version + " · " + v.release_name;
const items = async (url) => (await api(url)).items;
async function download(url, filename) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(await api(url));
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
async function enter(u) {
  role = u.role;
  me = u.identity;
  menu =
    role === "mentor"
      ? {
          home: "工作台",
          cases: "版本与用例",
          exam: "能力测评",
          profiles: "学生与画像",
          plan: "分配审核",
          feedback: "学生反馈",
          report: "执行报告",
          review: "版本复盘",
          bench: "评测历史",
        }
      : {
          tasks: "我的任务",
          exam: "我的测评",
          feedback: "我的反馈",
          profiles: "我的能力",
        };
  menu.inbox = "消息中心";
  $("roleGate").classList.add("hidden");
  $("app").classList.remove("hidden");
  $("roleTitle").textContent = role === "mentor" ? "带教端" : "学生端";
  brandNav();
  rid = Number(sessionStorage.release) || undefined;
  for (const k in menu) on("nav-" + k, () => show(k));
  await show(Object.keys(menu)[0]);
  refreshInbox();
  setInterval(refreshInbox, 12000);
}
async function show(k = page) {
  page = k;
  document.body.classList.remove("expanded");
  document.body.dataset.view = k;
  $("actions").innerHTML = "";
  $("crumb").textContent = menu[k];
  window.scrollTo(0, 0);
  $("pageTitle").textContent = menu[k];
  for (const key in menu) $("nav-" + key).classList.toggle("active", key === k);
  V.innerHTML = "<p>正在加载…</p>";
  try {
    if (role === "student")
      return await { tasks, exam: answer, feedback, profiles, inbox }[k]();
    [students, versions] = await Promise.all([
      items("/auth/students"),
      items("/releases"),
    ]);
    if (!stage()) rid = versions[0]?.id;
    if (!students.some((s) => s.tester_id === tid))
      tid = students[0]?.tester_id;
    V.innerHTML = "";
    $("actions").innerHTML =
      versions.length &&
      ["home", "cases", "exam", "plan", "report", "review"].includes(k)
        ? row(
            icon("layers"),
            `<select aria-label="当前版本" id="version">${versions.map((v) => opt(v.id, title(v), rid)).join("")}</select>`,
          )
        : "";
    if (!rid && ["plan", "report", "review"].includes(k))
      return (V.innerHTML = box(
        "还没有版本",
        "请先在「版本与用例」导入 Excel 并创建版本。",
      ));
    await {
      home,
      cases,
      exam,
      profiles,
      plan,
      feedback,
      report,
      review,
      bench,
      inbox,
    }[k]();
    if ($("version"))
      $("version").onchange = (e) => {
        rid = Number(e.target.value);
        sessionStorage.release = rid;
        show();
      };
  } catch (e) {
    V.innerHTML = box("加载失败", esc(e.message) + btn("retry", "重试"));
    on("retry", () => show());
  }
}
async function cases() {
  const staged = await items("/test_cases"),
    list = rid ? await items(rel() + "/cases") : [];
  V.innerHTML +=
    '<div class="setup">' +
    box(
      "①　导入用例",
      `<p>Excel 必填 caswid、summary。可选步骤、前置条件、预期结果、模块、优先级和难度（1–5，对应 L1、L2、L2、L3、L4）。</p>${row('<input id="file" type="file" accept=".xlsx,.xlsm">', btn("preview", "预览 Excel"))}<div id="previewList"></div><details><summary>从 Jira 导入</summary>${row('<input id="jql" placeholder="JQL 查询">', btn("jira", "导入 Jira"))}</details>`,
    ) +
    box(
      "②　创建版本 · " + staged.length + " 条用例",
      row(
        '<input id="ver" placeholder="版本号"><input id="batch" placeholder="批次名称，如 Alpha 1">',
        btn("create", "创建版本"),
      ) +
        esc(
          staged
            .slice(0, 3)
            .map((c) => c.summary)
            .join(" / "),
        ),
    ) +
    "</div>" +
    (rid
      ? box(
          "当前版本用例 · " + list.length + " 条",
          row(filter, pick, btn("analyze", "规则分析与复用")) +
            '<div class="row" id="aiProgress"></div><div id="caseList"></div>',
        )
      : "");
  on("preview", async () => {
    const f = $("file").files[0];
    if (!f) throw Error("请选择 Excel");
    const body = new FormData();
    body.append("file", f);
    const p = await post("/imports/cases/preview", body);
    $("previewList").innerHTML =
      `共 ${p.count} 条，展示前 20 条` +
      table(
        "用例 模块",
        p.items.map((c) => [esc(c.caswid + " " + c.summary), esc(c.module)]),
      ) +
      (p.duplicates.length
        ? "重复编号 " + esc(p.duplicates.join("、"))
        : p.count
          ? btn("import", "确认导入")
          : "空表");
    if ($("import"))
      on("import", async () => {
        await post("/imports/cases", body);
        sessionStorage.staging = "yes";
        await show();
        $("ver").focus();
        tell("已导入，请创建版本");
      });
  });
  on("jira", async () => {
    await post("/integrations/jira/cases", {
      jql: $("jql").value,
      limit: 1000,
    });
    sessionStorage.staging = "yes";
    await show();
  });
  on("create", async () => {
    const version = $("ver").value.trim(),
      release_name = $("batch").value.trim();
    if (!version || !release_name || !staged.length)
      throw Error("请先导入用例，填写版本和批次");
    if (
      versions.some(
        (v) => v.version === version && v.release_name === release_name,
      )
    )
      throw Error("版本和批次已存在");
    rid = (await post("/releases", { version, release_name })).id;
    sessionStorage.removeItem("staging");
    sessionStorage.release = rid;
    await post(rel() + "/analyze");
    await show();
    tell("版本已创建");
  });
  if (!rid) return;
  const setup = V.querySelector(".setup");
  const panel = setup.nextElementSibling;
  $("actions").insertAdjacentHTML(
    "beforeend",
    btn("setupToggle", icon("plus") + "新建版本"),
  );
  function switchMode(editing) {
    setup.hidden = !editing;
    panel.hidden = editing;
    $("setupToggle").innerHTML = editing
      ? "返回用例列表"
      : icon("plus") + "新建版本";
  }
  switchMode(Boolean(sessionStorage.staging));
  on("setupToggle", () => {
    switchMode(setup.hidden);
    sessionStorage.removeItem("staging");
  });
  const url = rel();
  function draw(req) {
    if (page !== "cases" || url !== rel()) return;
    const byCode = new Map(req.map((x) => [x.caswid, x]));
    $("caseList").innerHTML =
      table(
        "用例 模块 优先级 能力要求 操作",
        list.map((c, i) => [
          detail(c),
          esc(c.module),
          esc(c.priority),
          esc(
            byCode
              .get(c.caswid)
              ?.requirements.map(
                (r) => (skills[r.skill] || r.skill) + " " + r.minimum,
              )
              .join("、") || "待分析",
          ),
          btn("analyzeCase" + i, "查看分析") +
            "<br><small>" +
            esc(byCode.get(c.caswid)?.review || "待复核") +
            "</small>",
        ]),
      ) + '<div id="edit"></div>';
    list.forEach((c, i) =>
      on("analyzeCase" + i, async () => {
        const profile = await api(
          url + "/requirements?caswid=" + enc(c.caswid),
        );
        if (page === "cases" && url === rel()) analysisView(c, profile);
      }),
    );
    search();
  }
  draw(await items(url + "/requirements"));
  if (page === "cases" && url === rel()) await batchControls(url, draw);
  if (page === "cases" && url === rel())
    on("analyze", async () => {
      const data = await post(url + "/analyze");
      draw(data.items);
      tell("已更新 " + data.items.length + " 条能力要求");
    });
}
function detail(c) {
  return `<details><summary>${esc(c.caswid)} · ${esc(c.summary)}</summary><p>前置条件　${esc(c.precondition)}</p><p>执行步骤　${esc(c.steps)}</p><p>预期结果　${esc(c.expected_result)}</p></details>`;
}
async function exam() {
  const papers = await items("/assessments");
  if (!papers.some((p) => p.id == aid)) aid = papers[0]?.id;
  $("actions").insertAdjacentHTML(
    "beforeend",
    btn("generate", "快速测评 · 6 题") +
      btn("fullExam", "综合测评 · 12 题") +
      btn("smartExam", "模型选材组卷"),
  );
  if (!aid)
    V.innerHTML = box(
      "暂无测评",
      "选择测试版本后，新建试卷并核对评分要点，再发布给学生。",
    );
  on("generate", async () => {
    if (!rid) throw Error("请先创建版本");
    aid = (await post(rel() + "/exam")).id;
    await show();
  });
  for (const id of ["fullExam", "smartExam"])
    on(id, async () => {
      if (!rid) throw Error("请先创建版本");
      const ai = id === "smartExam";
      if (ai && !(await modelReady())) return;
      aid = (await post(rel() + "/comprehensive?ai=" + ai)).id;
      await show();
    });
  if (!aid) return;
  const base = "/assessments/" + aid,
    paper = await api(base),
    subs = await items(base + "/submissions");
  V.insertAdjacentHTML(
    "beforeend",
    box(
      "测评管理",
      row(
        `<select id="papers">${papers.map((p) => opt(p.id, p.title + " · " + p.created_at, aid)).join("")}</select>`,
        pill(labels[paper.status], paper.status),
        btn("publish", "发布给全员"),
      ) +
        "<details><summary>预览试卷与评分要点</summary>" +
        paper.assessment.questions
          .map(
            (q) =>
              `<p>${esc(q.prompt)}<br>参考要点　${esc(q.expected_points.join("、"))}</p>`,
          )
          .join("") +
        "</details>",
    ) +
      box(
        "答卷与初评",
        table(
          "学生 状态 操作",
          students.map((s, i) => {
            const sub = subs.find((x) => x.tester_id === s.tester_id);
            return [
              esc(s.name),
              sub ? (sub.grading_status ? "已评分" : "已交卷") : "未提交",
              sub
                ? btn(
                    "grade" + i,
                    sub.grading_status ? "重新初评" : "离线初评",
                  ) + btn("aiGrade" + i, "模型初评")
                : "—",
            ];
          }),
        ),
      ),
  );
  if (paper.status === "draft") {
    const qs = paper.assessment.questions;
    V.insertAdjacentHTML(
      "beforeend",
      box(
        "修改草稿",
        `<input id="paperTitle" value="${esc(paper.title)}">` +
          qs
            .map(
              (q, i) =>
                `<p>${skills[q.dimension]} · ${esc(q.question_type)} · ${esc(q.source_case_ids.join("、"))}</p><textarea id="prompt${i}">${esc(q.prompt)}</textarea>` +
                (q.options.length
                  ? `<select id="point${i}">${q.options.map((x) => opt(x, x, q.expected_points[0])).join("")}</select>`
                  : `<label>评分要点，用顿号分隔<input id="point${i}" value="${esc(q.expected_points.join("、"))}"></label>` +
                    btn("suggest" + i, "模型出题建议") +
                    `<div id="suggestion${i}"></div>`),
            )
            .join("") +
          btn("savePaper", "保存试卷修改"),
      ),
    );
    qs.forEach((q, i) => {
      if (!$("suggest" + i)) return;
      on("suggest" + i, async () => {
        const target = $("suggestion" + i);
        if (!(await modelReady())) return;
        const a = await post(
          base + "/questions/" + enc(q.question_id) + "/suggest",
        );
        if (!target.isConnected) return;
        target.innerHTML =
          "<p>" +
          esc(a.question) +
          "</p>" +
          btn("take" + i, "采用建议并继续编辑");
        on("take" + i, () => {
          const prefix = q.prompt.includes("\n")
            ? q.prompt.split("\n").slice(0, -1).join("\n")
            : q.source_case_ids.join("、");
          $("prompt" + i).value = prefix + "\n" + a.question;
          target.textContent = "请核对题意与评分要点后保存";
        });
      });
    });
    const draft = $("savePaper").closest(".box");
    draft.previousElementSibling.hidden = true;
    on("savePaper", async () => {
      await post("/offline/" + aid + "/edit", {
        title: $("paperTitle").value,
        prompts: qs.map((q, i) => $("prompt" + i).value),
        points: qs.map((q, i) =>
          q.options.length
            ? [$("point" + i).value]
            : $("point" + i)
                .value.split("、")
                .map((x) => x.trim()),
        ),
      });
      await show();
      tell("已保存草稿");
    });
  }
  $("papers").onchange = (e) => {
    aid = e.target.value;
    show();
  };
  on("publish", async () => {
    if (
      $("paperTitle") &&
      ($("paperTitle").value !== paper.title ||
        paper.assessment.questions.some(
          (q, i) =>
            $("prompt" + i).value !== q.prompt ||
            $("point" + i).value !== q.expected_points.join("、"),
        ))
    )
      throw Error("请先保存试卷修改");
    await post(base + "/publish");
    const a = await post(base + "/assign-all");
    await show();
    tell("已发布给 " + a.assigned + " 名学生");
  });
  students.forEach((s, i) => {
    for (const mode of ["grade", "aiGrade"])
      if ($(mode + i))
        on(mode + i, async () => {
          const ai = mode === "aiGrade";
          if (ai && !(await modelReady())) return;
          if (
            subs.some((x) => x.tester_id === s.tester_id && x.grading_status) &&
            !confirm("重新初评后需再次审核，继续吗？")
          )
            return;
          await post(
            "/offline/" + aid + "/grade/" + enc(s.tester_id) + "?ai=" + ai,
          );
          tid = s.tester_id;
          await show("profiles");
        });
  });
}
async function answer() {
  const a = await api(mine() + "/assessment", undefined, true);
  if (!a || a.status === "submitted") {
    V.innerHTML = box(
      "测评状态",
      a ? "答卷已提交，请等待带教复核。" : "暂无已发布的试卷",
    );
    return;
  }
  const base = "/assessments/" + a.assessment_id,
    p = (await api(base)).assessment;
  V.innerHTML =
    box(esc(p.title), esc(p.instructions)) +
    '<form id="answers">' +
    p.questions
      .map((q, i) =>
        box(
          i + 1 + "　" + esc(q.question_type) + " · " + esc(q.prompt),
          q.options.length
            ? q.options
                .map(
                  (o) =>
                    `<label><input required type="radio" name="q${i}" value="${esc(o)}"> ${esc(o)}</label>`,
                )
                .join("")
            : `<textarea required name="q${i}" placeholder="填写答案"></textarea>` +
                (q.question_type === "实操题"
                  ? `<input name="proof${i}" placeholder="实操证据说明或记录位置">`
                  : ""),
        ),
      )
      .join("") +
    btn("submit", "提交答卷") +
    "</form>";
  $("answers").onsubmit = safe(async () => {
    const data = new FormData($("answers"));
    const answers = p.questions.map((q, i) => ({
      question_id: q.question_id,
      answer: data.get("q" + i),
      practical_evidence: [data.get("proof" + i)?.trim()].filter(Boolean),
    }));
    await post(base + "/submissions", {
      tester_id: me,
      assessment_id: a.assessment_id,
      answers,
    });
    await show();
  });
}
async function profiles() {
  const mentor = role === "mentor";
  if (!mentor) tid = me;
  V.innerHTML = mentor
    ? box(
        "团队成员 · " + students.length + " 人",
        row(
          '<input id="name" placeholder="学生姓名">',
          btn("add", "生成账号与邀请码"),
        ) +
          '<p id="invite"></p>' +
          row(
            "查看画像",
            `<select id="people" aria-label="查看画像">${person(tid)}</select>`,
          ) +
          '<div class="members">' +
          students
            .map(
              (s, i) =>
                `<button id="person${i}" class="hue${i % 4} ${s.tester_id === tid ? "chosen" : ""}"><span class="user"><i>${esc(s.name.slice(-1))}</i>${esc(s.name)}</span><small>${esc(s.tester_id)}</small></button>`,
            )
            .join("") +
          "</div>",
      )
    : "";
  if (mentor) {
    students.forEach((s, i) =>
      on("person" + i, () => {
        tid = s.tester_id;
        return show();
      }),
    );
    $("people").onchange = (e) => {
      tid = e.target.value;
      show();
    };
    on("add", async () => {
      const a = await post("/auth/student", {
        tester_id: "S" + crypto.randomUUID().slice(0, 8),
        name: $("name").value.trim(),
      });
      tid = a.tester_id;
      await show();
      $("invite").textContent =
        "请保存账号 " + tid + "　一次性展示邀请码 " + a.invite_code;
    });
  }
  const path = "/tester-profiles/" + enc(tid);
  const a = tid ? await api(path, undefined, true) : null;
  if (tid) showExperience(path).catch((e) => tell(e.message, true));
  if (!a) {
    V.insertAdjacentHTML(
      "beforeend",
      box(
        "暂无画像",
        "<p>完成测评并通过带教审核后，可在这里查看能力等级。</p>" +
          btn("gotoExam", mentor ? "管理测评" : "查看我的测评"),
      ),
    );
    on("gotoExam", () => show("exam"));
    return;
  }
  const dims = a.profile.dimensions;
  V.insertAdjacentHTML(
    "beforeend",
    box(
      "六维画像 · " + state(a.status),
      "<p>" +
        state(a.source) +
        " · " +
        esc(a.created_at) +
        "　等级从 L1 到 L4 递增。初评仅供参考，实操能力须核对证据后手动定级。</p>" +
        (a.profile.release_changes?.length
          ? box(
              "复盘变更 · 原画像 #" + esc(a.profile.base_profile_id),
              table(
                "能力 前后变化 证据",
                a.profile.release_changes.map((c) => [
                  skills[c.dimension],
                  state(c.before) +
                    " → " +
                    state(dims.find((d) => d.dimension === c.dimension)?.level),
                  "版本 #" +
                    esc(c.rid) +
                    " · 执行 #" +
                    esc(c.event_id) +
                    " · " +
                    esc(c.note),
                ]),
              ),
            )
          : "") +
        radar(dims) +
        table(
          "能力 等级 依据",
          dims.map((d) => [
            skills[d.dimension],
            `<meter min="0" max="4" value="${Number(d.level[1]) || 0}"></meter>` +
              (mentor
                ? `<select id="${esc(d.dimension)}">${["Unknown", "L1", "L2", "L3", "L4"].map((x) => opt(x, labels[x] || x, d.level)).join("")}</select>`
                : state(d.level)),
            esc(d.rationale) +
              "<details><summary>查看作答与依据</summary>" +
              d.evidence.map(esc).join("<br>") +
              "</details>",
          ]),
        ) +
        (mentor
          ? '<textarea id="comment" placeholder="调整等级时请说明依据"></textarea>' +
            row(
              btn("approve", "保存并通过"),
              btn("more", "要求补充"),
              btn("reject", "驳回"),
            )
          : ""),
    ),
  );
  if (!mentor) return;
  on("approve", async () => {
    const levels = Object.fromEntries(
      dims.map((d) => [d.dimension, $(d.dimension).value]),
    );
    await post("/offline/review/" + enc(tid), {
      profile_id: a.id,
      levels,
      comment: $("comment").value,
    });
    await show();
    tell("已审核，可参与分配");
  });
  for (const [id, decision] of [
    ["more", "needs_update"],
    ["reject", "rejected"],
  ])
    on(id, async () => {
      await post(path + "/review", {
        decision,
        reviewer: me,
        profile_id: a.id,
        comment: $("comment").value,
      });
      await show();
    });
  await observations(path, a);
  const evidence = await items(path + "/evidence");
  const provider = await api("/system/model-status");
  V.insertAdjacentHTML(
    "beforeend",
    box(
      "执行证据",
      table(
        "提交时间 记录",
        evidence.map((e, i) => [
          esc(e.created_at),
          e.evidence_type === "file"
            ? btn("proof" + i, "下载附件")
            : esc(e.content),
        ]),
      ),
    ) +
      box(
        "可选模型辅助",
        (provider.configured && provider.provider !== "qwen-cpu"
          ? btn("suggest", "调用已配置模型生成建议")
          : "本地模式请使用上方「引用记录」生成调整建议。") +
          '<div id="proposal"></div>',
      ),
  );
  evidence.forEach((e, i) => {
    if ($("proof" + i))
      on("proof" + i, () =>
        download(
          "/evidence/" + e.id + "/download",
          e.content.split(/[\\/]/).pop(),
        ),
      );
  });
  if ($("suggest"))
    on("suggest", async () => {
      if (!confirm("将发送画像和执行证据至已配置模型，可能计费。继续吗？"))
        return;
      const p = await post(path + "/propose-update");
      $("proposal").innerHTML =
        esc(p.summary) +
        table(
          "维度 调整 依据",
          p.changes.map((c) => [
            skills[c.dimension],
            state(c.before) + " → " + state(c.after),
            esc(c.reason),
          ]),
        ) +
        btn("apply", "保存为待审核画像");
      on("apply", async () => {
        await post(path + "/apply-update", p);
        await show();
      });
    });
}
async function plan() {
  const list = await items(rel() + "/cases"),
    existing = await items(rel() + "/assignments");
  if (existing.length) {
    const detached = [
      ...new Set(
        existing
          .filter((a) => !students.some((s) => s.tester_id === a.tester_id))
          .map((a) => a.tester_id),
      ),
    ];
    V.innerHTML +=
      (detached.length
        ? '<p class="notice">未关联学生账号的执行人　' +
          esc(detached.join("、")) +
          "。对应任务不会出现在其他学生的列表中，可在下方换人。</p>"
        : "") +
      box(
        "已发布 · " + existing.length + " 条",
        row(
          filter,
          pick,
          '<select id="statusPick" aria-label="任务状态"><option value="">全部状态</option><option value="assigned">待执行</option><option value="in_progress">进行中</option><option value="completed">已完成</option></select>',
        ) +
          table(
            "用例 执行人 状态 调整",
            existing.map((a, i) => [
              `<small>${esc(a.caswid)} · ${esc(a.module)}</small>${esc(a.summary)}`,
              esc(a.name),
              pill(labels[a.status] || a.status, a.status),
              btn("trail" + i, "审核记录") +
                (a.status === "assigned" ? btn("change" + i, "手动转交") : ""),
            ]),
          ) +
          '<div id="edit"></div>',
      );
    V.querySelectorAll("tbody tr").forEach(
      (r, i) => (r.dataset.status = existing[i].status),
    );
    search();
    existing.forEach((a, i) => {
      on("trail" + i, () => decisionHistory(a));
      if ($("change" + i)) on("change" + i, () => edit(a));
    });
    await assistantPanel();
    return;
  }
  V.innerHTML += box(
    "能力分配",
    row(
      list.length + " 条用例 · 仅已审核的学生参与",
      btn("run", "生成分配预览"),
      btn("assistedPlan", "模型辅助匹配"),
      '<span id="matchProgress" role="status"></span>',
    ) + '<div id="draft"></div>',
  );
  await assistantPanel();
  const url = rel(),
    cacheKey = "plan:" + me + url;
  const saved = sessionStorage.getItem(cacheKey);
  on("run", () => renderPlan(false));
  on("assistedPlan", async () => {
    if (!(await modelReady())) return;
    const output = $("matchProgress"),
      other = $("run");
    other.disabled = true;
    output.textContent =
      "正在按每组最多 10 条用例匹配，可能需要几分钟。请保留此页。";
    try {
      await renderPlan(false, true);
    } finally {
      other.disabled = false;
      output.textContent = "";
    }
  });
  if (saved) {
    $("draft").innerHTML = btn("resumePlan", "恢复上次预览（15 分钟内）");
    on("resumePlan", () => renderPlan(true));
  }
  async function renderPlan(resume, ai = false) {
    const last = resume ? JSON.parse(saved) : {};
    const response = resume
      ? { preview: await post(url + "/resume", { preview_id: last.key }) }
      : ai
        ? { preview: await post(url + "/assisted-preview") }
        : await runAgent("preview");
    if (page !== "plan" || rel() !== url) return;
    if (!response.preview) return;
    const p = response.preview,
      assigned = new Map(p.assignments.map((a) => [a.caswid, a.tester_id])),
      missing = new Map(p.unassigned);
    const judgments = new Map(
      p.judgments.map((j) => [j.caswid + "|" + j.tester_id, j]),
    );
    $("draft").innerHTML =
      '<p class="danger">' +
      p.warnings.map(esc).join(" · ") +
      '</p><div id="quotas"></div><div id="edit"></div>' +
      row(
        filter,
        '<select id="statusPick" aria-label="筛选预览"><option value="">全部用例</option><option value="pending">仅待处理</option><option value="changed">仅手动调整</option><option value="risk">需指导或核实</option></select>',
        '<span id="counts"></span>',
      ) +
      table(
        "用例 执行人 匹配依据（当前/要求）",
        list.map((c, i) => [
          detail(c),
          `<select id="who${i}"><option value="">待处理</option>${person(assigned.get(c.caswid), p.people)}</select>`,
          `<span id="why${i}"></span><div><button id="match${i}">比较候选人</button></div><input id="exception${i}" hidden placeholder="填写此条的指导或补证安排">`,
        ]),
      ) +
      '<div class="approval"><input id="reason" placeholder="手动调整后，请说明原因和协助安排">' +
      btn("confirmPlan", "确认发布") +
      "</div>";
    search();
    function update() {
      const counts = new Map(),
        notes = {},
        changes = [];
      list.forEach((c, i) => {
        const id = $("who" + i).value,
          j = judgments.get(c.caswid + "|" + id);
        const risk = id && (!j || !["适合", "高度适合"].includes(j.decision));
        $("exception" + i).hidden = !risk;
        if (risk) notes[c.caswid] = $("exception" + i).value.trim();
        $("who" + i).closest("tr").dataset.status = !id
          ? "pending"
          : risk
            ? "risk"
            : id !== assigned.get(c.caswid)
              ? "changed"
              : "default";
        counts.set(id, (counts.get(id) || 0) + 1);
        if (id !== assigned.get(c.caswid)) changes.push([c.caswid, id]);
        $("why" + i).textContent = j
          ? j.decision + " · " + j.reason.replace(/A0[1-6]/g, (k) => skills[k])
          : missing.get(c.caswid) || "请指定执行人";
        $("why" + i).className =
          !j || !["适合", "高度适合"].includes(j.decision) ? "danger" : "";
      });
      $("counts").textContent =
        "待处理 " +
        (counts.get("") || 0) +
        "　" +
        p.people
          .map((t) => t.name + " " + (counts.get(t.tester_id) || 0))
          .join(" / ");
      $("confirmPlan").disabled =
        !capacityView(p, list, counts) || counts.has("") || !list.length;
      if ($("statusPick").value) $("search").oninput();
      sessionStorage.setItem(
        cacheKey,
        JSON.stringify({
          key: p.preview_id,
          edits: Object.fromEntries(changes),
          notes,
          reason: $("reason").value,
        }),
      );
      return Object.fromEntries(changes);
    }
    list.forEach((c, i) => {
      if (last.edits && Object.hasOwn(last.edits, c.caswid))
        $("who" + i).value = last.edits[c.caswid];
      $("exception" + i).value = last.notes?.[c.caswid] || "";
      $("exception" + i).onchange = update;
      on("match" + i, () => {
        $("edit").innerHTML = box(
          esc(c.summary),
          matchingEvidence(p.judgments.filter((j) => j.caswid === c.caswid)),
        );
        openDrawer("匹配依据 · " + c.caswid);
      });
      $("who" + i).onchange = update;
    });
    $("reason").value = last.reason || "";
    $("reason").onchange = update;
    update();
    on("confirmPlan", async () => {
      const overrides = update(),
        reason = $("reason").value;
      if (Object.keys(overrides).length && !reason.trim())
        throw Error("请填写调整依据");
      const notes = JSON.parse(sessionStorage.getItem(cacheKey)).notes;
      if (Object.values(notes).some((v) => !v))
        throw Error("请逐条填写指导或补证安排");
      if (!confirm("确认向学生发布这批任务？")) return;
      await post(url + "/confirm", {
        preview_id: p.preview_id,
        overrides,
        notes,
        reason,
      });
      sessionStorage.removeItem(cacheKey);
      await show();
      tell("已发布");
    });
  }
}
async function edit(a, feedbackId) {
  const url = "/releases/" + (a.release_id || rid);
  const people = (await items("/testers")).filter(
    (t) =>
      t.tester_id !== a.tester_id &&
      students.some((s) => s.tester_id === t.tester_id),
  );
  const advice = feedbackId
    ? await post(url + "/assistant", {
        mode: "feedback",
        feedback_id: feedbackId,
      })
    : null;
  $("edit").innerHTML =
    (advice
      ? box(
          "接手建议",
          esc(advice.answer) +
            table(
              "学生 匹配情况",
              advice.recommendations.map((j) => [
                esc(name(j.tester_id)),
                esc(j.reason.replace(/A0[1-6]/g, (k) => skills[k])),
              ]),
            ),
        )
      : "") +
    box(
      "调整任务 · " + esc(a.caswid),
      row(
        `<select id="target"><option value="">选择接手学生</option>${person("", people)}</select>`,
        '<input id="note" placeholder="换人原因">',
        btn("move", "确认换人"),
      ),
    );
  if (!people.length) {
    $("edit").innerHTML = box(
      "暂无可接手的学生",
      "请先在「学生与画像」中审核其他学生的能力画像。",
    );
    openDrawer("调整执行人");
    return;
  }
  openDrawer("调整执行人");
  on("move", async () => {
    const reason = $("note").value.trim(),
      new_tester_id = $("target").value;
    if (!reason || !new_tester_id) throw Error("请填写原因并选择学生");
    const p = await post(url + "/assignments/" + enc(a.caswid) + "/preview", {
      reason,
      new_tester_id,
    });
    if (p.before.tester_id !== a.tester_id)
      throw Error("执行人已经变化，请刷新");
    if (
      !confirm(
        "单向转交会改变两人任务数。确认将 " +
          a.caswid +
          " 交给 " +
          name(new_tester_id) +
          "？",
      )
    )
      return;
    await post(url + "/confirm", {
      preview_id: p.preview_id,
      feedback_id: feedbackId,
    });
    await show();
    tell("换人成功");
  });
}
async function feedback() {
  const mentor = role === "mentor",
    list = await items(mentor ? "/feedback" : mine() + "/feedback");
  V.innerHTML = box(
    mentor ? "待处理反馈" : "反馈记录",
    table(
      "任务 说明 状态 处理",
      list.map((a, i) => [
        esc((mentor ? name(a.tester_id) + " / " : "") + a.caswid),
        esc(a.reason),
        state(a.status),
        mentor
          ? row(
              `<input id="reply${i}" placeholder="回复内容">`,
              btn("done" + i, "回复并结束"),
              btn("swap" + i, "交换建议"),
              btn("move" + i, "手动转交"),
            )
          : esc(a.response),
      ]),
    ) + '<div id="edit"></div>',
  );
  if (mentor)
    list.forEach((a, i) => {
      on("swap" + i, () => swapDrawer(a));
      on("move" + i, () => edit(a, a.id));
      on("done" + i, async () => {
        const response = $("reply" + i).value.trim();
        if (!response) throw Error("请输入回复");
        await post("/feedback/" + a.id + "/resolve", {
          response,
          status: "resolved",
        });
        await show();
      });
    });
}
async function tasks() {
  const list = (await items(mine() + "/assignments")).sort(
      (a, b) =>
        Number(a.status === "completed") - Number(b.status === "completed"),
    ),
    done = list.filter((a) => a.status === "completed").length;
  if (!list.length) {
    V.innerHTML = box(
      "我的任务",
      '<div class="zero">' +
        icon("tasks") +
        "<h2>暂无分配任务</h2><p>带教发布任务后，这里会显示用例、设备与执行状态。</p>" +
        row(btn("gotoExam", "查看测评"), btn("sync", "刷新任务")) +
        "</div>",
    );
    on("gotoExam", () => show("exam"));
    on("sync", () => show());
    return;
  }
  V.innerHTML =
    cards(
      {
        全部任务: list.length,
        待完成: list.length - done,
        已完成: done,
        阻塞: list.filter((a) => a.result === "Blocked").length,
      },
      ["layers", "clock", "check", "feedback"],
    ) +
    box(
      "任务列表",
      row(
        filter,
        pick,
        '<select id="statusPick" aria-label="执行状态"><option value="">全部状态</option><option value="assigned">待执行</option><option value="Blocked">阻塞</option><option value="Pass">通过</option><option value="Fail">失败</option></select>',
        btn("refresh", "刷新"),
      ) +
        table(
          "用例 版本 设备 状态 操作",
          list.map((a, i) => [
            `<small>${esc(a.caswid)} · ${esc(a.module)}</small>${esc(a.summary)}`,
            esc(title(a)),
            esc(a.execution_device),
            pill(
              { Pass: "通过", Fail: "失败", Blocked: "阻塞" }[a.result] ||
                labels[a.status] ||
                a.status,
              a.result || a.status,
            ),
            btn("open" + i, a.status === "completed" ? "查看详情" : "执行任务"),
          ]),
        ),
    ) +
    '<div id="edit"></div>';
  V.querySelectorAll("tbody tr").forEach(
    (r, i) => (r.dataset.status = list[i].result || list[i].status),
  );
  search();
  on("refresh", () => show());
  list.forEach((a, i) =>
    on("open" + i, () => {
      const path =
        "/releases/" + a.release_id + "/assignments/" + enc(a.caswid);
      $("edit").innerHTML = box(
        esc(a.summary),
        `<dl><dt>前置条件</dt><dd>${esc(a.precondition || "无")}</dd><dt>操作步骤</dt><dd>${esc(a.steps || "未填写")}</dd><dt>预期结果</dt><dd>${esc(a.expected_result || "未填写")}</dd></dl><p>${esc(a.comment)}　${esc(a.bug_id)}</p>` +
          (a.status === "completed"
            ? "<p>已完成 · " + esc(a.result) + "</p>"
            : "<h3>记录执行结果</h3>" +
              row(
                '<select id="result" aria-label="执行结果"><option value="Pass">通过</option><option value="Fail">失败</option><option value="Blocked">阻塞</option></select><input type="date" id="day" aria-label="执行日期"><input id="bug" placeholder="缺陷编号">',
              ) +
              '<textarea id="comment" placeholder="执行备注"></textarea>' +
              executionFields()) +
          row(
            '<input type="file" id="proof" aria-label="日志、截图或镜像附件，单个最多20MB">',
            btn("upload", "上传附件 ≤ 20 MB"),
          ) +
          (a.status === "completed"
            ? ""
            : btn("save", "提交结果") +
              "<h3>遇到问题？向带教反馈</h3>" +
              row(
                '<select id="type"><option>任务过难</option><option>任务过简单</option><option>重复度高</option><option>环境异常</option><option>其他</option></select><input id="reason" placeholder="补充说明">',
                btn("send", "提交反馈"),
              )),
      );
      openDrawer(a.caswid + " · " + title(a));
      on("upload", async () => {
        const f = $("proof").files[0];
        if (!f) throw Error("请选择证据文件");
        const data = new FormData();
        data.append("file", f);
        await post(path + "/evidence-file?created_by=" + enc(me), data);
        tell("证据已上传");
      });
      if (!$("save")) return;
      $("day").value = new Date(
        Date.now() - new Date().getTimezoneOffset() * 60000,
      )
        .toISOString()
        .slice(0, 10);
      $("result").onchange = () => {
        if ($("result").value === "Fail")
          $("config").closest("details").open = true;
      };
      on("save", async () => {
        const result = $("result").value;
        if (!$("day").value) throw Error("请选择日期");
        await post(path + "/execution", {
          execution_date: $("day").value,
          result,
          bug_id: $("bug").value,
          comment: $("comment").value,
          completed: result !== "Blocked",
          ...Object.fromEntries(
            [
              "config",
              "image_file",
              "image_path",
              "image_version",
              "log_text",
            ].map((id) => [id, $(id).value.trim()]),
          ),
        });
        await show();
        tell("结果已保存");
      });
      on("send", async () => {
        await post(path + "/feedback", {
          reason: $("type").value + " · " + $("reason").value,
        });
        await show("feedback");
        tell("已发送给带教");
      });
    }),
  );
}
async function report() {
  const url = rel(),
    s = await api(url + "/summary"),
    bugs = await items(url + "/bugs");
  V.innerHTML +=
    grid({
      任务总数: s.total,
      完成: s.completed,
      剩余: s.remaining,
      缺陷记录: s.bug_count,
    }) +
    box(
      "学生进度",
      progress(s) +
        row(btn("export", "导出 Excel"), btn("toReview", "版本复盘")),
    ) +
    box(
      "缺陷明细",
      table(
        "缺陷 用例 执行人 日期 备注",
        bugs.map((x, i) => [
          btn("bug" + i, esc(x.bug_id)),
          `<small>${esc(x.caswid)}</small>${esc(x.summary)}`,
          esc(x.name),
          esc(x.execution_date),
          esc(x.comment),
        ]),
      ) + '<div id="edit"></div>',
    );
  bugs.forEach((x, i) => {
    const b = $("bug" + i);
    on(b.id, () => bugView(url, x.result_id));
    b.closest("tr").classList.add("clickable");
    b.closest("tr").onclick = (e) => {
      if (!e.target.closest("button")) b.click();
    };
  });
  on("toReview", () => show("review"));
  on("export", () =>
    download(rel() + "/export", "TestPilot-" + stage().version + ".xlsx"),
  );
}
async function bench() {
  V.innerHTML = box(
    "评测历史",
    table(
      "实验 日期 建议",
      (await api("/benchmarks/experiments")).map((x) =>
        [x.name, x.created_at, x.recommendation].map(esc),
      ),
    ),
  );
}
document.querySelectorAll("[data-role]").forEach(
  (b) =>
    (b.onclick = () => {
      role = b.dataset.role;
      $("loginBox").classList.remove("hidden");
      $("credential").textContent = role === "mentor" ? "密码" : "邀请码";
      $("loginUser").placeholder = role === "mentor" ? "带教账号" : "学生账号";
      $("loginPass").placeholder = role === "mentor" ? "密码" : "邀请码";
      $("loginUser").focus({ preventScroll: true });
      document
        .querySelectorAll("[data-role]")
        .forEach((x) => x.classList.toggle("chosen", b === x));
    }),
);
document.querySelector("[data-role=mentor]").click();
$("loginBox").onsubmit = safe(async () => {
  const u = await post("/auth/login", {
    role,
    username: $("loginUser").value.trim(),
    password: $("loginPass").value,
  });
  sessionStorage.tp = token = u.token;
  await enter(u);
});
on("logout", async () => {
  try {
    await post("/auth/logout");
  } finally {
    Object.keys(sessionStorage)
      .filter((k) => k.startsWith("plan:"))
      .forEach((k) => sessionStorage.removeItem(k));
    sessionStorage.removeItem("tp");
    location.reload();
  }
});
api("/health")
  .then(() => ($("health").textContent = "服务正常"))
  .catch(() => {
    $("health").className = "danger";
    $("health").textContent = "连接失败";
  });
$("modelState").textContent = "本地规则分配";
if (token) safe(async () => enter(await api("/auth/me")))();

async function refreshInbox() {
  if (!token || !$("nav-inbox")) return;
  try {
    const { unread: count } = await api("/inbox");
    $("bell").classList.toggle("unread", !!count);
    $("nav-inbox").querySelector("span").textContent =
      "消息中心" + (count ? " · " + count : "");
  } catch {
    /* 离线时保留上次读数 */
  }
}
async function observations(path, a) {
  const events = await items(path + "/observations"),
    history = await items(path + "/history");
  V.insertAdjacentHTML(
    "beforeend",
    box(
      "执行记录与画像调整",
      "<p>选择有具体行为证据的记录，提交建议后仍需审核。阻塞不参与评级。</p>" +
        table(
          "版本与用例 结果 备注 操作",
          events.map((e, i) => [
            esc(e.version + " · " + e.caswid + " " + e.summary),
            esc(e.result),
            esc(e.comment),
            a.status === "approved" && e.result.toLowerCase() !== "blocked"
              ? btn("observe" + i, "引用记录")
              : "—",
          ]),
        ) +
        '<div id="observation"></div>',
    ) +
      box(
        "画像历史",
        table(
          "时间 状态 六维等级 审核意见",
          history.map((h) => [
            esc(h.created_at),
            state(h.status),
            h.profile.dimensions
              .map((d) => skills[d.dimension] + " " + state(d.level))
              .join(" / "),
            esc(h.comment),
          ]),
        ),
      ),
  );
  events.forEach((e, i) => {
    if ($("observe" + i))
      on("observe" + i, () => {
        $("observation").innerHTML = box(
          "复核 " + esc(e.caswid),
          row(
            `<select id="dimension">${a.profile.dimensions.map((d) => opt(d.dimension, skills[d.dimension] + " · " + (labels[d.level] || d.level))).join("")}</select>`,
            `<select id="level">${["L1", "L2", "L3", "L4"].map((x) => opt(x, x)).join("")}</select>`,
          ) +
            '<textarea id="behavior" placeholder="说明现场观察到的具体行为"></textarea>' +
            btn("propose", "提交待审建议"),
        );
        on("propose", async () => {
          await post(path + "/observations/" + e.id, {
            profile_id: a.id,
            dimension: $("dimension").value,
            level: $("level").value,
            note: $("behavior").value,
          });
          await show();
          tell("建议已保存，审核通过后生效");
        });
        $("observation").scrollIntoView();
      });
  });
}
async function assistantPanel() {
  const m = await api("/system/model-status");
  V.insertAdjacentHTML(
    "afterbegin",
    box(
      "分配助手",
      row(
        btn("inspect", "检查版本"),
        m.configured
          ? `<label><input type="checkbox" data-provider="${esc(m.provider)}" id="useModel"> 使用 ${esc(m.model)} 选择后续建议</label>`
          : "本地分析 · 不发送数据",
      ) + '<div id="analysis"></div>',
    ),
  );
  $("inspect").closest(".box").classList.add("agent");
  on("inspect", () => runAgent("inspect"));
  dialoguePanel(m);
}
async function runAgent(mode) {
  const use_model = Boolean($("useModel")?.checked);
  if (
    use_model &&
    $("useModel").dataset.provider !== "qwen-cpu" &&
    !confirm("将发送本版统计数字给已配置模型，外部服务可能计费。继续吗？")
  )
    throw Error("已取消");
  const out = await post(rel() + "/assistant", { mode, use_model });
  $("analysis").innerHTML =
    `<p class="muted">${esc(out.steps.join(" → "))}</p><p>${esc(out.answer)}</p>` +
    (out.commentary
      ? "<p>模型建议　" + esc(out.commentary) + "</p>"
      : esc(out.model_error));
  return out;
}
