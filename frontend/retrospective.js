async function review() {
  const url = rel() + "/review",
    d = await api(url);
  if (page !== "review" || rel() + "/review" !== url) return;
  const ready = !d.blockers.length;
  const archived = d.archive;
  const details = archived
    ? `<p>已由 ${esc(archived.actor)} 于 ${esc(archived.date)} 保存快照</p><p>${esc(archived.snapshot.note)}</p>`
    : ready
      ? row(
          '<input id="archiveNote" maxlength="500" placeholder="交付说明与遗留事项">',
          btn("archiveNow", "确认保存快照"),
        )
      : "<p>" + d.blockers.map(esc).join(" · ") + "</p>";
  V.innerHTML =
    grid({
      用例总数: d.total,
      已完成: d.completed,
      未分配: d.missing.length,
      未结反馈: d.open,
    }) +
    box(
      "交付检查",
      row(
        pill(
          archived ? "已保存" : ready ? "可交付" : "有待处理项",
          ready ? "completed" : "open",
        ),
        btn("reviewReport", "执行报告"),
        btn("reviewFeedback", "处理反馈"),
        btn("reviewExport", "导出工作簿"),
      ) +
        details +
        (d.missing.length || d.remaining.length
          ? `<details><summary>查看未完成及未分配用例</summary><p>未分配　${esc(d.missing.join("、") || "无")}</p><p>未完成　${esc(d.remaining.join("、") || "无")}</p></details>`
          : ""),
    ) +
    box(
      "学生复盘",
      "<p>选择已完成的执行记录，核对具体表现。缺少依据时保留原等级。</p>" +
        table(
          "学生 已完成 待处理反馈 画像 操作",
          d.people.map((p, i) => [
            esc(p.name) + " · " + esc(p.tid),
            p.completed + " / " + p.assigned,
            p.pending,
            !p.linked
              ? "未关联账号"
              : p.status === "missing"
                ? "未测评"
                : state(p.status),
            !p.linked
              ? "—"
              : p.status === "pending_review" || !p.profile_id
                ? btn("profile" + i, "查看画像")
                : btn("retro" + i, "复盘证据"),
          ]),
        ) +
        '<div id="edit"></div>',
    ) +
    box(
      "本版审核记录",
      row(
        '<input id="auditQuery" placeholder="搜索操作人或记录内容">',
        '<input id="auditDay" aria-label="审核日期" type="date">',
      ) + '<div id="auditResults"></div>',
    );
  on("reviewReport", () => show("report"));
  on("reviewFeedback", () => show("feedback"));
  $("reviewExport").disabled =
    !d.assigned || !!(d.missing.length + d.extra.length + d.duplicates.length);
  on("reviewExport", () =>
    download(rel() + "/export", "TestPilot-" + stage().version + ".xlsx"),
  );
  if ($("archiveNow"))
    on("archiveNow", async () => {
      const note = $("archiveNote").value.trim();
      if (!note) throw Error("请填写交付说明");
      if (
        !confirm(
          "保存本版交付快照？快照将保留当前记录，后续审核不会修改这份快照。",
        )
      )
        return;
      await post(url + "/archive", { revision: d.revision, note });
      await show("review");
    });
  d.people.forEach((p, i) => {
    if ($("retro" + i)) on("retro" + i, () => reviewPerson(url, p));
    if ($("profile" + i))
      on("profile" + i, () => {
        tid = p.tid;
        return show("profiles");
      });
  });
  function filterAudit() {
    const query = $("auditQuery").value.trim().toLowerCase(),
      day = $("auditDay").value;
    $("auditResults").innerHTML = table(
      "时间（UTC） 操作人 操作",
      d.timeline
        .filter(
          (x) =>
            x.date.startsWith(day) &&
            (x.actor + " " + x.note).toLowerCase().includes(query),
        )
        .map((x) => [esc(x.date), esc(x.actor), esc(x.note)]),
    );
  }
  $("auditDay").onchange = filterAudit;
  $("auditQuery").oninput = filterAudit;
  filterAudit();
}

async function reviewPerson(url, p) {
  const path = url + "/students/" + enc(p.tid),
    d = await api(path);
  if (page !== "review" || rel() + "/review" !== url) return;
  const dims = d.profile.dimensions,
    events = d.events;
  const edit = $("edit");
  edit.innerHTML = box(
    esc(p.name) + " · 已审核画像 #" + p.profile_id,
    (d.feedback.length
      ? "<details><summary>本版反馈与处理</summary>" +
        d.feedback
          .map(
            (f) =>
              "<p>" +
              esc(
                f.caswid +
                  " · " +
                  f.reason +
                  " · " +
                  (f.response || state(f.status)),
              ) +
              "</p>",
          )
          .join("") +
        "</details>"
      : "") +
      (events.length
        ? `<p>每项变更都要引用执行记录并说明观察到的行为。审核通过后用于后续分配。</p>
 ${btn("reviewAI", "请模型查找能力证据")}<p id="reviewSuggestion" role="status"></p>` +
          dims
            .map((x) => {
              const k = x.dimension;
              return `<details id="section${k}"><summary>${skills[k]}　${state(x.level)}</summary>
 <label>建议等级<select id="level${k}">${Array.from(
   new Set([x.level, "L1", "L2", "L3", "L4"]),
 )
   .map((l) => opt(l, state(l) + (l === x.level ? "（保持）" : ""), x.level))
   .join("")}</select></label>
 <label>引用记录<select id="event${k}"><option value="">选择执行记录</option>${events.map((e) => opt(e.id, e.caswid + " · " + e.execution_date + " · " + e.result + " · " + e.summary, "")).join("")}</select></label>
 <p id="quote${k}"></p>
 <label>具体行为<textarea id="note${k}" maxlength="500" placeholder="说明观察到的操作、排查过程或复现依据"></textarea></label></details>`;
            })
            .join("") +
          btn("proposalSave", "提交画像复核")
        : "<p>暂无可引用的新记录。已阻塞、未完成和已用于通过审核的记录不会重复使用。</p>"),
  );
  openDrawer("版本复盘 · " + p.tid);
  if (!events.length) return;
  for (const x of dims) {
    const k = x.dimension;
    $("event" + k).onchange = () => {
      const e = events.find((item) => item.id == $("event" + k).value);
      $("quote" + k).textContent = e
        ? "执行 #" +
          e.id +
          " · " +
          (e.comment || "没有文字备注，需补充现场观察")
        : "";
    };
  }
  on("reviewAI", async () => {
    if (!(await modelReady())) return;
    const target = $("reviewSuggestion");
    target.textContent = "正在核对执行备注…";
    let a;
    try {
      a = await post(path + "/suggest", { revision: d.revision });
    } catch (e) {
      target.textContent = "模型未能完成分析，可继续手动选择证据。";
      throw e;
    }
    if (!target.isConnected) return;
    target.textContent = a.message;
    if (a.event_id) {
      const k = a.dimension;
      target.insertAdjacentHTML(
        "beforeend",
        "<br>" +
          skills[k] +
          " · " +
          esc(a.level) +
          " " +
          btn("takeReview", "引用建议"),
      );
      on("takeReview", () => {
        $("section" + k).open = true;
        $("level" + k).value = a.level;
        $("event" + k).value = a.event_id;
        $("event" + k).onchange();
        $("note" + k).focus();
      });
    }
  });
  on("proposalSave", async () => {
    const changes = dims
      .filter((x) => $("level" + x.dimension).value !== x.level)
      .map(({ dimension: k }) => ({
        dimension: k,
        level: $("level" + k).value,
        event_id: Number($("event" + k).value),
        note: $("note" + k).value.trim(),
      }));
    if (!changes.length || changes.some((c) => !c.note || !c.event_id))
      throw Error("请选择变更等级，并逐项填写依据和引用记录");
    await post(path + "/propose", { revision: d.revision, changes });
    edit.closest("dialog")?.close();
    tid = p.tid;
    await show("profiles");
    tell("建议已保存，审核通过后生效");
  });
}

function dialoguePanel(config) {
  const url = rel() + "/assistant";
  let context = {};
  $("analysis").insertAdjacentHTML(
    "afterend",
    `<details id="talk"><summary>询问分配助手</summary>
 <div id="turns" aria-live="polite"></div>
 <form id="askForm"><div class="row"><input required id="askText" maxlength="500" placeholder="例如，为什么把 QA-12 分给他？"><button id="askButton" class="primary">提问</button></div></form>
 ${row(btn("askReady", "检查交付"), btn("askFeedback", "待处理反馈"), btn("askLeft", "未完成任务"))}
 ${config.configured ? '<label><input type="checkbox" id="routeAI"> 让模型根据提问选择查询工具</label>' : ""}</details>`,
  );
  const turns = $("turns");
  async function ask(question) {
    if (!question || $("askButton").disabled) return;
    const use_model = !!$("routeAI")?.checked;
    if (use_model && !(await modelReady())) return;
    const button = $("askButton");
    button.disabled = true;
    try {
      const a = await post(url, {
        mode: "dialogue",
        question,
        context,
        use_model,
      });
      if (!turns.isConnected) return;
      context = a.context || {};
      turns.insertAdjacentHTML(
        "beforeend",
        `<article><strong>${esc(question)}</strong><p>${esc(a.answer)}</p><small>${esc(a.steps.join(" · "))}</small> <button>前往${esc(menu[a.destination])}</button></article>`,
      );
      const go = turns.lastElementChild.querySelector("button");
      if (a.intent === "preview" && $("run")) go.textContent = "生成预览";
      if (a.context?.feedback_id) go.textContent = "查看交换方案";
      go.onclick = safe(async () => {
        if (a.intent === "preview" && $("run")) {
          $("run").click();
          return;
        }
        if (a.context?.tid) tid = a.context.tid;
        await show(a.destination);
        if (a.context?.feedback_id && page === "feedback") {
          const f = (await items("/feedback")).find(
            (x) => x.id === a.context.feedback_id,
          );
          if (f) await swapDrawer(f);
          else tell("反馈状态已变化，已刷新列表");
        }
      });
      turns.scrollTop = turns.scrollHeight;
      $("askText").value = "";
    } finally {
      button.disabled = false;
    }
  }
  $("askForm").onsubmit = safe(() => ask($("askText").value.trim()));
  for (const id of ["askReady", "askFeedback", "askLeft"])
    on(id, () => ask($(id).textContent));
}
