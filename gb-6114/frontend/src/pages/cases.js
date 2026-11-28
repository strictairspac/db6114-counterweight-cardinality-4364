import { api } from "../api/workbench.js";
import { errorText, field } from "../components/common/fields.js";
import { empty, pageHeading, section } from "../components/common/panel.js";
import { table } from "../components/common/table.js";
import { submit } from "../hooks/submit.js";
import { navigate } from "../router/router.js";
import { el } from "../utils/dom.js";
import { time } from "../utils/format.js";

function queueForm(config, selected) {
  if (selected.purged_at) {
    return empty("原卷已清理，不再受理新的复检单；已接的复检单仍可照常出证。");
  }
  const form = el("form", {class: "queue-form"},
    field(config.parameter_label, el("input", {
      name: "parameter", type: "number", min: 1, max: config.max_parameter, required: true, value: config.default_parameter,
    })),
    el("button", {type: "submit"}, "提交执行"), errorText());
  submit(form, async values => {
    const run = await api.enqueue(selected.id, {parameter: Number(values.get("parameter"))});
    navigate(`runs/${run.id}`);
  });
  return form;
}

function registration(config, selected) {
  const data = selected && selected.payload ? JSON.stringify(selected.payload, null, 2) : "{}";
  const form = el("form", {id: "case-form"},
    field("名称", el("input", {name: "title", required: true, minlength: 2, maxlength: 120, value: selected ? `${selected.title} · 复演` : ""})),
    field("说明", el("input", {name: "description", maxlength: 420, value: selected?.description || ""})),
    field(`${config.unit}内容`, el("textarea", {name: "payload", spellcheck: "false", required: true, rows: 12}, data),
      selected ? "可以保留演示数据，也可以编辑 JSON 后保存。" : "输入业务 JSON。"),
    errorText(), el("button", {type: "submit"}, "保存资料"));
  submit(form, async values => {
    let payload;
    try {
      payload = JSON.parse(values.get("payload"));
    } catch {
      throw new Error("资料 JSON 无法解析，请检查括号、引号和逗号");
    }
    const entry = await api.createCase({title: values.get("title"), description: values.get("description"), payload});
    navigate(`cases/${entry.id}`);
  });
  return form;
}

function purgePanel() {
  const issue = errorText();
  const report = el("p", {class: "stack"});
  const button = el("button", {type: "button", onclick: async () => {
    button.disabled = true;
    issue.textContent = "";
    try {
      const result = await api.purge();
      report.textContent = result.purged.length ? `已清理 ${result.purged.length} 个到期原卷。` : "当前没有到期原卷。";
      window.dispatchEvent(new Event("sessionchange"));
    } catch (error) {
      issue.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }}, "立即清理到期原卷");
  return section("到期原卷清理",
    el("p", {}, "清理立即执行，不等队列跑完；到期原卷清空后不留副本，已接的复检单仍照常用封存证据出证。"),
    button, report, issue);
}

function retentionTable(status) {
  return table(["编号", "名称", "到期时间", "状态"], status.volumes.map(volume => [
    volume.code, volume.title,
    volume.expires_at ? time(volume.expires_at) : "—",
    volume.purged ? "已清理" : "在库",
  ]), "原卷留存状态");
}

export async function casesPage(config, user, route) {
  const cases = await api.cases();
  const selected = cases.find(item => item.id === route.id) ?? cases.at(-1);
  const operator = user.role === "operator";
  const librarian = user.role === "librarian";
  const retention = librarian ? await api.retention() : null;
  const payloadView = selected && selected.payload
    ? el("pre", {}, JSON.stringify(selected.payload, null, 2))
    : empty("原卷已清理，业务数据不再保留，也不留副本。");
  return el("div", {class: "page"},
    pageHeading(config.modules[1], `${config.unit} · ${config.fixture}`),
    section("资料目录", cases.length ? table(["编号", "名称", "说明", "状态", "操作"], cases.map(item =>
      [item.code, item.title, item.description,
        item.purged_at ? "已清理" : "在库",
        el("a", {href: `#cases/${item.id}`, "aria-current": item.id === selected?.id ? "true" : null}, "选用")]), "资料目录") :
      empty("这里还没有资料。")),
    el("div", {class: "split case-split"},
      section(selected ? selected.title : "等待选择资料", selected ?
        [el("p", {}, selected.description), operator ? queueForm(config, selected) : empty("当前账号可查看此资料。"),
          el("details", {}, el("summary", {}, "查看业务数据"), payloadView)] :
        empty("先登记一条资料，再提交执行。")),
      operator ? section("登记新资料", registration(config, selected)) : null),
    librarian ? purgePanel() : null,
    librarian ? section("原卷留存", retentionTable(retention)) : null);
}
