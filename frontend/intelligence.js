async function modelReady() {
  const m = await api("/system/model-status");
  if (!m.configured) throw Error("未配置模型，请使用规则分析或本地试卷");
  return (
    m.provider === "qwen-cpu" ||
    confirm(
      "将调用 " +
        m.model +
        " 处理用例或作答内容。请确认服务地址、数据授权及可能的费用。",
    )
  );
}

async function batchControls(url, draw) {
  const panel = $("aiProgress");
  if (!panel) return;
  const path = url + "/analysis/";
  let paused = true;
  const active = () => page === "cases" && url === rel() && panel.isConnected;
  const render = (j) => {
    if (!active()) return;
    const total = j.codes.length;
    panel.innerHTML =
      (total
        ? `<progress value="${j.done}" max="${total}"></progress> 已处理 ${j.done} / ${total} · 复用 ${j.reused} · 失败 ${j.failed.length} `
        : "") +
      (paused
        ? btn("aiRun", j.done < total ? "继续模型分析" : "批量模型分析")
        : btn("aiStop", "暂停")) +
      (j.failed.length
        ? `<details><summary>失败记录</summary>${j.failed.map((x) => esc(x.code + " · " + x.error)).join("<br>")}${paused && j.done === total ? btn("aiRetry", "重试失败项") : ""}</details>`
        : "");
    if (paused) on("aiRun", () => run(false));
    else
      on("aiStop", () => {
        paused = true;
        tell("当前用例完成后暂停");
      });
    if ($("aiRetry")) on("aiRetry", () => run(true));
  };
  async function run(retry) {
    if (!(await modelReady()) || !active()) return;
    let j = await post(path + "job?retry=" + retry);
    paused = false;
    try {
      while (active() && !paused && j.done < j.codes.length) {
        render(j);
        j = await post(path + "next");
      }
    } finally {
      paused = true;
      if (active()) {
        render(j);
        if (!document.querySelector("dialog[open]"))
          draw(await items(url + "/requirements"));
      }
    }
  }
  render(await api(path + "job"));
}

function auditCase(c, p) {
  const path = rel() + "/analysis/",
    query = "?caswid=" + enc(c.caswid);
  const fields = {
    summary: "摘要",
    steps: "步骤",
    precondition: "前置条件",
    expected_result: "预期结果",
    module: "模块",
  };
  const pick = (id, values, value) =>
    `<select id="${id}">${values.map((x) => opt(x, x, value)).join("")}</select>`;
  const detail = $("edit");
  detail.insertAdjacentHTML(
    "afterbegin",
    box(
      "分析与复核",
      row(
        pill(esc(p.source || "规则")),
        esc(p.model || ""),
        esc(p.review || "待复核"),
        p.origin ? esc("复用版本 #" + p.origin_release) : "",
      ) +
        `<p>难度 ${esc(p.difficulty || c.difficulty)} / 5　${esc(p.risk || "风险待核对")}</p><p>关联模块　${esc((p.modules || [c.module]).join("、"))}</p>
 <blockquote>${esc(fields[p.evidence_field] || "摘要")} · ${esc(p.evidence || c.summary)}</blockquote>` +
        (p.source === "带教" ? "" : btn("oneAI", "模型重新分析")) +
        `<details><summary>修改并确认能力要求</summary>` +
        table(
          "维度 要求 最低等级",
          Object.entries(skills).map(([k, label]) => {
            const r = p.requirements.find((x) => x.skill === k);
            return [
              label,
              pick("kind" + k, ["不要求", "核心", "辅助"], r?.kind || "不要求"),
              pick(
                "min" + k,
                ["L1", "L2", "L3", "L4", "Unknown"],
                r?.minimum || "L2",
              ),
            ];
          }),
        ) +
        `<label>难度 ${pick("difficultyEdit", [1, 2, 3, 4, 5], p.difficulty || c.difficulty)}</label>
 <label>依据字段<select id="proofField">${Object.keys(fields)
   .filter((k) => c[k])
   .map((k) => opt(k, fields[k], p.evidence_field))
   .join("")}</select></label>
 <label>风险<input id="riskEdit" value="${esc(p.risk)}" maxlength="500"></label>
 <label>关联模块（顿号分隔）<input id="modsEdit" value="${esc((p.modules || [c.module]).join("、"))}"></label>
 <label>复核依据<textarea id="whyEdit" maxlength="500"></textarea></label>` +
        btn("reviewCase", "确认并保存") +
        '</details><details><summary>版本与修改历史</summary><div id="caseTimeline"></div></details>',
    ),
  );
  const timeline = $("caseTimeline");
  items(path + "history" + query)
    .then((xs) => {
      timeline.innerHTML =
        xs
          .map(
            ({ analysis: x, ...h }) =>
              `<p>版本 #${h.release} · ${esc(h.date)} · ${esc(h.actor)} · ${esc(x.source)} · ${h.changed ? "原文有变" : "相同内容"}${Object.entries(
                h.changes,
              )
                .map(
                  ([k, v]) =>
                    "<br>" +
                    fields[k] +
                    " · " +
                    esc(v.before) +
                    " → " +
                    esc(v.after),
                )
                .join(
                  "",
                )}<br>难度 ${x.difficulty}　${esc(x.requirements.map((r) => skills[r.skill] + r.minimum + r.kind).join("、"))}<br>${esc(x.note || x.risk)} · ${esc(x.evidence)}</p>`,
          )
          .join("") || "尚未保存分析";
    })
    .catch((e) => (timeline.textContent = e.message));
  async function save(action, body) {
    const dialog = detail.closest("dialog");
    const x = await post(path + action + query, body);
    if (!dialog?.open) return;
    dialog.addEventListener(
      "close",
      safe(async () => {
        await show("cases");
        if (page === "cases") analysisView(c, x);
      }),
      { once: true },
    );
    dialog.close();
  }
  if ($("oneAI"))
    on("oneAI", async () => {
      if (await modelReady()) {
        tell("正在读取用例原文…");
        await save("model");
      }
    });
  on("reviewCase", async () => {
    const requirements = Object.keys(skills)
      .map((skill) => ({
        skill,
        minimum: $("min" + skill).value,
        kind: $("kind" + skill).value,
      }))
      .filter((x) => x.kind !== "不要求");
    if (
      !$("whyEdit").value.trim() ||
      !requirements.some((x) => x.kind === "核心")
    )
      throw Error("至少选择一项核心能力并填写依据");
    await save("review", {
      revision: p.revision || 0,
      requirements,
      difficulty: Number($("difficultyEdit").value),
      note: $("whyEdit").value,
      risk: $("riskEdit").value,
      modules: $("modsEdit")
        .value.split("、")
        .map((x) => x.trim())
        .filter(Boolean),
      evidence_field: $("proofField").value,
    });
  });
}

async function showExperience(path) {
  const x = await api(path + "/experience");
  if (page !== "profiles" || path !== "/tester-profiles/" + enc(tid)) return;
  V.insertAdjacentHTML(
    "beforeend",
    box(
      "模块实践记录",
      "<p>只统计本人完成且能确认执行人的任务。数量仅说明接触经历，不自动定级。</p>" +
        table(
          "模块 已完成 涉及版本 最近执行",
          x.modules.map((m) => [
            esc(m.module),
            m.tasks,
            m.releases,
            esc(m.recent),
          ]),
        ) +
        "<details><summary>六维等级变化</summary>" +
        table(
          "时间 来源 状态 " + Object.values(skills).join(" "),
          x.history.map((h) => [
            esc(h.date),
            esc(h.source) + (h.exam ? " · 试卷 #" + esc(h.exam) : ""),
            state(h.status),
            ...Object.keys(skills).map(
              (k) =>
                state(h.levels[k]) +
                (h.evidence[k] || h.levels[k] === "Unknown" ? "" : " · 缺依据"),
            ),
          ]),
        ) +
        "</details>",
    ),
  );
}
