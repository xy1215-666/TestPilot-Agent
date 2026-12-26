function facts(values) {
  return (
    '<dl class="facts">' +
    Object.entries(values)
      .map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v || "未记录")}</dd>`)
      .join("") +
    "</dl>"
  );
}
function caseFacts(c) {
  return facts({
    用例编号: c.caswid,
    所属模块: c.module,
    优先级: c.priority,
    难度: c.difficulty && c.difficulty + " / 5",
    前置条件: c.precondition,
    执行步骤: c.steps,
    预期结果: c.expected_result,
  });
}
function analysisView(c, profile) {
  const edit = $("edit");
  edit.innerHTML = box(
    esc(c.summary),
    pill(esc(profile.source || "规则")) +
      `<p>依据本版本的用例内容和难度，列出执行人需要达到的最低能力等级。</p>` +
      profile.requirements
        .map(
          (r) =>
            `<div class="requirement"><strong>${esc(skills[r.skill] || r.skill)}</strong>${pill(r.minimum)}<small>${esc(r.kind)} · ${esc(r.reason || "按用例要求匹配")}</small></div>`,
        )
        .join("") +
      "<h3>用例详情</h3>" +
      caseFacts(c),
  );
  openDrawer("能力分析 · " + c.caswid);
  auditCase(c, profile);
}
function executionFields() {
  return `<details class="context"><summary>环境配置、镜像与日志</summary>
 <label>实际配置<textarea id="config" maxlength="3000" placeholder="设备型号、显示器、网络、应用版本、外设与策略"></textarea></label>
 <label>镜像版本<input id="image_version" maxlength="200" placeholder="版本号 / Build"></label>
 <label>镜像文件名<input id="image_file" maxlength="500" placeholder="镜像文件名和扩展名"></label>
 <label>镜像位置<input id="image_path" maxlength="1000" placeholder="共享目录或制品库地址"></label>
 <label>采集日志<textarea id="log_text" maxlength="20000" placeholder="粘贴脱敏后的日志，或在下方上传日志文件"></textarea></label>
 <small>请移除密码、令牌和个人信息。大镜像请记录存放位置。</small></details>`;
}
function attachment(x, i) {
  if (!x.id)
    return `<div class="attachment"><small>${esc(x.created_by)} · 现场记录</small><p>${esc(x.text)}</p></div>`;
  return `<div class="attachment">${row(pill(x.kind), esc(x.name), x.available ? btn("getFile" + i, "下载") : "文件缺失")}
 <small>${esc(x.created_by)} · ${x.available ? Math.ceil(x.size / 1024) + " KB" : "不可下载"}</small>
 ${x.preview ? `<details><summary>预览日志${x.size > 16384 ? "（前 16 KB）" : ""}</summary><pre>${esc(x.preview)}</pre></details>` : ""}</div>`;
}
async function bugView(url, id) {
  const x = await api(url + "/bugs/" + id);
  if (page !== "report" || url !== rel()) return;
  const c = x.case;
  const network =
    c.network_type === "wired_server" ? "服务器网线" : c.network_type;
  const edit = $("edit");
  edit.innerHTML = box(
    esc(x.summary),
    row(
      pill(x.result, "Fail"),
      esc(x.name),
      esc(x.execution_date),
      esc(title(x)),
    ) +
      "<h3>实际结果与备注</h3><p>" +
      esc(x.comment || "未填写") +
      "</p>" +
      "<h3>测试用例</h3>" +
      caseFacts({ ...x, ...c }) +
      "<h3>设备与环境</h3>" +
      facts({
        执行设备: x.device,
        目标设备: c.target_device,
        网络: network,
        执行版本: c.execution_version || x.version,
        环境状态: x.environment_status,
        预置配置: c.environment_state,
        实际配置: x.config,
        外设与资源: c.required_resources?.join("、"),
        依赖用例: c.dependency_ids?.join("、"),
      }) +
      "<h3>系统镜像</h3>" +
      facts({
        安装介质: c.installation_media,
        镜像版本: x.image_version || c.image_version,
        镜像文件: x.image_file || c.image_file,
        存放位置: x.image_path || c.image_path,
      }) +
      "<h3>本次执行日志</h3>" +
      (x.log_text
        ? `<pre>${esc(x.log_text)}</pre>`
        : "<p>未填写日志文本，请查看任务附件。</p>") +
      "<h3>任务附件与现场记录</h3><small>以下记录属于同一任务，可能包含其他复测批次的材料。</small>" +
      (x.attachments.map(attachment).join("") || "<p>暂无附件</p>"),
  );
  openDrawer("缺陷详情 · " + x.bug_id);
  edit.parentElement.classList.add("bugDrawer");
  x.attachments.forEach((f, i) => {
    if (f.available)
      on("getFile" + i, () =>
        download("/evidence/" + f.id + "/download", f.name),
      );
  });
}
function boundary(day, next = false) {
  const d = new Date(day + "T00:00:00");
  if (next) d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 19).replace("T", " ");
}
async function inbox() {
  V.innerHTML = box(
    "消息记录",
    `<div class="row filters">
 <label>开始日期<input type="date" id="fromDay"></label><label>结束日期<input type="date" id="toDay"></label>
 <label>阅读状态<select id="seen"><option value="">全部</option><option value="false">未读</option><option value="true">已读</option></select></label>
 ${btn("sync", "查询")}<button id="reset">重置</button></div>
 <div class="heading"><small id="amount"></small>${btn("read", "全部已读")}</div>
 <div id="messages"></div><div class="row" id="pager"></div>`,
  );
  const root = $("messages");
  let cursor = [],
    seq = 0;
  async function load(restart = true) {
    const ticket = ++seq,
      from = $("fromDay").value,
      to = $("toDay").value,
      status = $("seen").value;
    if (from && to && from > to) {
      $("read").disabled = true;
      root.textContent = "结束日期不能早于开始日期";
      $("amount").textContent = "";
      $("pager").replaceChildren();
      return;
    }
    if (restart) cursor = [];
    const query = new URLSearchParams();
    if (from) query.set("start", boundary(from));
    if (to) query.set("end", boundary(to, true));
    if (status) query.set("seen", status);
    if (cursor.length) query.set("before", cursor.at(-1));
    $("read").disabled = true;
    const data = await api("/inbox?" + query),
      list = data.items;
    if (ticket !== seq || !root.isConnected) return;
    if (!list.length && cursor.length) {
      cursor.pop();
      return load(false);
    }
    const filtered = !!(from || to || status);
    $("amount").textContent =
      `共 ${data.total} 条 · 全部未读 ${data.unread} 条`;
    $("read").textContent = filtered || cursor.length ? "本页已读" : "全部已读";
    $("read").disabled =
      !list.some((x) => !x.seen) &&
      !(data.unread && !filtered && !cursor.length);
    root.innerHTML = table(
      "状态 消息 接收时间 操作",
      list.map((x, i) => [
        pill(x.seen ? "已读" : "未读", x.seen ? "seen" : "unseen"),
        esc(x.body),
        esc(
          new Date(x.created_at.replace(" ", "T") + "Z").toLocaleString(
            "zh-CN",
            { hour12: false },
          ),
        ),
        row(
          x.seen ? "" : btn("mark" + i, "标为已读"),
          btn("go" + i, menu[x.target] || "查看"),
        ),
      ]),
    );
    async function read(payload) {
      await post("/inbox/read", payload);
      await refreshInbox();
    }
    list.forEach((x, i) => {
      if (!x.seen)
        on("mark" + i, async () => {
          await read({ ids: [x.id] });
          await load(false);
        });
      on("go" + i, async () => {
        if (!x.seen) await read({ ids: [x.id] });
        await show(x.target);
      });
    });
    on("read", async () => {
      await read(
        filtered || cursor.length
          ? { ids: list.map((x) => x.id) }
          : { through: list[0]?.id || 0 },
      );
      await load(false);
    });
    $("pager").innerHTML =
      (cursor.length ? btn("prev", "上一页") : "") +
      (data.more ? btn("next", "下一页") : "");
    if ($("next"))
      on("next", () => {
        cursor.push(list.at(-1).id);
        return load(false);
      });
    if ($("prev"))
      on("prev", () => {
        cursor.pop();
        return load(false);
      });
  }
  for (const id of ["fromDay", "toDay", "seen"])
    $(id).onchange = safe(() => load());
  on("sync", () => load());
  on("reset", () => {
    for (const id of ["fromDay", "toDay", "seen"]) $(id).value = "";
    return load();
  });
  await load();
}
