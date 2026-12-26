function matchingEvidence(judgments) {
  return table(
    "学生 判断 匹配依据",
    judgments.map((j) => [
      esc(name(j.tester_id)) + "<br>画像 #" + esc(j.profile_id),
      esc(j.decision) + (j.model_vote ? "<br>模型 · " + esc(j.model_vote) : ""),
      esc(j.reason.replace(/A0[1-6]/g, (k) => skills[k])) +
        "<p>用例 · " +
        esc(j.source) +
        (j.revision ? " #" + j.revision : "") +
        "　" +
        esc(j.case_evidence) +
        "</p>" +
        "<details><summary>学生证据</summary>" +
        (j.evidence.map(esc).join("<br>") || "缺少证据") +
        "</details>",
    ]),
  );
}

async function decisionHistory(a) {
  const url = rel();
  const xs = await items(url + "/decisions?caswid=" + enc(a.caswid));
  if (url !== rel() || page !== "plan") return;
  $("edit").innerHTML =
    box(
      esc(a.summary),
      "<p>当前执行人　" + esc(a.name) + "</p>" + esc(a.reason),
    ) +
    (xs
      .map((x) =>
        box(
          {
            ability_publish: "发布",
            ability_swap: "交换",
            manual_transfer: "转交",
          }[x.action] +
            " · " +
            esc(name(x.owner)),
          "<small>" +
            esc(x.date) +
            "　" +
            esc(x.actor) +
            "</small><p>" +
            esc(x.note) +
            "</p>" +
            (x.judgments.length ? matchingEvidence(x.judgments) : ""),
        ),
      )
      .join("") || "<p>历史批次未保存完整的匹配快照。</p>");
  openDrawer("审核记录 · " + a.caswid);
}

function capacityView(p, list, counts) {
  const quotas = p.people.map((x) => counts.get(x.tester_id) || 0);
  const balanced =
    quotas.length && Math.max(...quotas) - Math.min(...quotas) <= 1;
  const low = Math.floor(list.length / Math.max(p.people.length, 1));
  const high = Math.ceil(list.length / Math.max(p.people.length, 1));
  const modules = new Map();
  list.forEach((c, i) => {
    const id = $("who" + i).value;
    if (!modules.has(id)) modules.set(id, new Map());
    const m = modules.get(id),
      k = c.module || "未分类";
    m.set(k, (m.get(k) || 0) + 1);
  });
  $("quotas").innerHTML =
    `<p>每人 ${low}${low === high ? "" : "–" + high} 条 · ${p.judgments.length} 项匹配 · ${esc(p.model || "本地规则")}</p>` +
    (!balanced
      ? '<p class="danger">名额失衡，请将超额学生的任务调给名额不足的学生。</p>'
      : "") +
    "<details><summary>按学生查看模块分布</summary>" +
    table(
      "学生 任务 模块",
      p.people.map((x, i) => [
        esc(x.name),
        quotas[i],
        Array.from(modules.get(x.tester_id) || [])
          .map(([k, v]) => esc(k) + " × " + v)
          .join("、"),
      ]),
    ) +
    "</details>";
  return balanced;
}

async function swapDrawer(a) {
  const path = "/feedback/" + a.id;
  const data = await post(path + "/swaps");
  if (page !== "feedback") return;
  const edit = $("edit");
  edit.innerHTML =
    box(
      esc(name(a.tester_id)) + " · " + esc(a.caswid),
      esc(a.reason) +
        "<p>" +
        esc(data.message) +
        "</p>" +
        (data.history?.length
          ? "<details><summary>该学生最近反馈</summary>" +
            data.history
              .map(
                (h) =>
                  "<p>" +
                  esc(h.caswid + " · " + h.reason + " / " + h.response) +
                  "</p>",
              )
              .join("") +
            "</details>"
          : ""),
    ) + '<div id="swapOptions"></div>';
  openDrawer("交换未开始的任务");
  function present(d) {
    if (!d.items.length) return;
    $("swapOptions").innerHTML = box(
      "选择替代任务",
      (d.items.length > 1 ? btn("aiSwap", "请模型从前五组中推荐") : "") +
        `<select id="alternative" aria-label="替代任务">${d.items.map((x, i) => opt(i, (x.recommended ? "模型推荐 · " : "") + name(x.other.tester_id) + " · " + x.other.caswid + " · 难度 " + x.receive.difficulty + " · " + x.other.summary, 0)).join("")}</select>` +
        '<div id="swapCompare"></div><label>回复学生并记录审核依据<textarea id="swapNote" maxlength="500"></textarea></label>' +
        btn("swapApprove", "确认交换两条任务"),
    );
    const select = $("alternative");
    function compare() {
      const x = d.items[select.value],
        b = x.other;
      $("swapCompare").innerHTML =
        table("任务 当前 交换后", [
          [
            esc(a.caswid + " · " + d.before.summary),
            esc(name(a.tester_id)),
            esc(b.name),
          ],
          [
            esc(b.caswid + " · " + b.summary),
            esc(b.name),
            esc(name(a.tester_id)),
          ],
        ]) + matchingEvidence([x.hand_over, x.receive]);
    }
    select.onchange = compare;
    compare();
    if ($("aiSwap"))
      on("aiSwap", async () => {
        if (!(await modelReady())) return;
        const old = $("swapNote").value;
        const fresh = await post(path + "/swaps?ai=true");
        if (!edit.closest("dialog")?.open) return;
        if (!fresh.items.length) throw Error("任务状态已变化，请重新打开反馈");
        present(fresh);
        $("swapNote").value = old;
      });
    on("swapApprove", async () => {
      const note = $("swapNote").value.trim();
      if (!note) throw Error("请填写审核依据和回复");
      const x = d.items[select.value];
      if (
        !confirm(
          "确认交换 " +
            a.caswid +
            " 和 " +
            x.other.caswid +
            " 并结束这条反馈？",
        )
      )
        return;
      await post(path + "/swap", { check: x.check, note });
      edit.closest("dialog")?.close();
      await show("feedback");
      tell("两条任务已交换，反馈已回复");
    });
  }
  present(data);
}
