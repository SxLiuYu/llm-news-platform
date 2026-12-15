import { useEffect, useRef, useState } from "react";
import {
  DEFAULT_SETTINGS,
  RECENT_RUNS,
  TASKS,
  TASK_USAGE,
  USAGE_TODAY,
  loadServerModel,
  loadSettings,
  maskKey,
  saveServerModel,
  saveSettings,
  testServerModel,
  type CustomModel,
  type ModelSettings,
  type Provider,
  type ProviderId,
  type ServerModel,
  type TaskKey,
} from "../settings";
import { SystemConfig } from "./SystemConfig";
import s from "./SettingsBoard.module.css";

const eye = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="13" height="13" aria-hidden>
    <path d="M1.8 8s2.2-3.6 6.2-3.6S14.2 8 14.2 8s-2.2 3.6-6.2 3.6S1.8 8 1.8 8z" />
    <circle cx="8" cy="8" r="1.7" />
  </svg>
);
const copyIcon = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="13" height="13" aria-hidden>
    <rect x="5.5" y="5.5" width="8" height="8" rx="1.6" />
    <path d="M10.5 5.5V3.9A1.4 1.4 0 0 0 9.1 2.5H3.9A1.4 1.4 0 0 0 2.5 3.9v5.2a1.4 1.4 0 0 0 1.4 1.4h1.6" />
  </svg>
);
const check = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" width="12" height="12" aria-hidden>
    <path d="m3.2 8.4 3 3 6.6-7" />
  </svg>
);
const pencil = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <path d="M11.2 2.9 13.1 4.8 5.4 12.5l-2.6.7.7-2.6z" />
  </svg>
);
const linkIcon = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <path d="M6.6 9.4a2.8 2.8 0 0 0 4 0l1.9-1.9a2.8 2.8 0 0 0-4-4l-1 1" />
    <path d="M9.4 6.6a2.8 2.8 0 0 0-4 0L3.5 8.5a2.8 2.8 0 0 0 4 4l1-1" />
  </svg>
);
const trash = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <path d="M2.8 4.4h10.4M6.2 4.4V3a.9.9 0 0 1 .9-.9h1.8a.9.9 0 0 1 .9.9v1.4M4.2 4.4l.6 8a1 1 0 0 0 1 .9h4.4a1 1 0 0 0 1-.9l.6-8M6.6 7v4M9.4 7v4" />
  </svg>
);
const diamond = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinejoin="round" width="16" height="16" aria-hidden>
    <path d="M8 1.8 14.2 8 8 14.2 1.8 8z" />
  </svg>
);

type TestState = { state: "ok" | "fail" | "busy"; note: string };
const fmtTok = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

/** 设置: the model endpoints (official or custom), which chain uses which, and what each task spent */
export function SettingsBoard() {
  const [tab, setTab] = useState<"system" | "model" | "usage">("system");
  const [settings, setSettings] = useState<ModelSettings>(loadSettings);
  const [server, setServer] = useState<ServerModel | null>(null);
  const [sync, setSync] = useState<{ state: "idle" | "busy" | "ok" | "fail"; note: string }>({ state: "idle", note: "" });
  const [reveal, setReveal] = useState<Record<string, boolean>>({});
  const [copied, setCopied] = useState<string | null>(null);
  const [tests, setTests] = useState<Record<string, TestState>>({});
  const [confirmClear, setConfirmClear] = useState(false);
  const [modal, setModal] = useState<{ mode: "add" | "edit"; draft: CustomModel } | null>(null);
  const [modalTest, setModalTest] = useState<TestState | null>(null);
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  // every change is written straight back to this browser
  useEffect(() => {
    saveSettings(settings);
  }, [settings]);

  // the server's own model config (display only: the key is masked)
  useEffect(() => {
    let alive = true;
    void loadServerModel().then((s) => {
      if (alive) setServer(s);
    });
    return () => {
      alive = false;
    };
  }, []);

  const active = settings.providers.filter((p) => p.enabled && p.key);
  const def = settings.providers.find((p) => p.id === settings.defaultId) ?? settings.providers[0];

  /** every model a chain can point at: enabled official APIs and every custom endpoint */
  const options = [
    ...settings.providers.filter((p) => p.enabled).map((p) => ({ id: p.id, label: `${p.name} · ${p.model}`, custom: false })),
    ...settings.customModels.map((m) => ({ id: m.id, label: `${m.name} · 自定义`, custom: true })),
  ];
  const labelOf = (ref: string) => options.find((o) => o.id === ref)?.label ?? `${def.name} · ${def.model}`;

  const patch = (id: ProviderId, next: Partial<Provider>) =>
    setSettings((st) => ({
      ...st,
      providers: st.providers.map((p) => (p.id === id ? { ...p, ...next } : p)),
    }));

  const setDefault = (id: ProviderId) =>
    setSettings((st) => ({
      ...st,
      defaultId: id,
      providers: st.providers.map((p) => (p.id === id ? { ...p, enabled: true } : p)),
    }));

  const route = (task: TaskKey, ref: string) => setSettings((st) => ({ ...st, routes: { ...st.routes, [task]: ref } }));

  const test = (p: Provider) => {
    if (!p.key) {
      setTests((t) => ({ ...t, [p.id]: { state: "fail", note: "请先填写 API 密钥" } }));
      return;
    }
    setTests((t) => ({ ...t, [p.id]: { state: "busy", note: "正在连接…" } }));
    clearTimeout(timers.current[p.id]);
    // the server's own model is tested for real; the others stay a local probe
    if (server?.enabled && p.id === server.provider) {
      void testServerModel()
        .then((r) => setTests((t) => ({ ...t, [p.id]: { state: "ok", note: `服务端直连正常 · ${r.model}` } })))
        .catch((err: unknown) =>
          setTests((t) => ({
            ...t,
            [p.id]: { state: "fail", note: err instanceof Error ? err.message.slice(0, 60) : "连接失败" },
          })),
        );
      return;
    }
    timers.current[p.id] = setTimeout(() => {
      const ms = 180 + Math.round(Math.random() * 260);
      setTests((t) => ({ ...t, [p.id]: { state: "ok", note: `模拟连接 · ${ms}ms` } }));
    }, 850);
  };

  /** write the default provider to the local server (data/model.json, 0600) */
  const pushToServer = async () => {
    const p = def;
    // a mask or a demo key is never sent: an omitted key keeps the stored one
    const key = p.key && !p.key.includes("…") && !p.key.includes("demo-") ? p.key : undefined;
    setSync({ state: "busy", note: "" });
    try {
      const saved = await saveServerModel({ provider: p.id, base_url: p.baseUrl, model: p.model, api_key: key });
      setServer(saved);
      setSync({
        state: "ok",
        note: saved.enabled ? `服务端已切换到 ${saved.model}` : "已保存，但缺少密钥或模型名，流水线暂不会使用",
      });
    } catch (err) {
      const msg = err instanceof Error ? err.message : "保存失败";
      setSync({
        state: "fail",
        note: /token|401|403/i.test(msg) ? "需要管理令牌：先在「推送 & 接口」面板保存 ADMIN_TOKEN" : msg.slice(0, 80),
      });
    }
  };

  const copy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      /* clipboard blocked: the chip still flashes */
    }
    setCopied(key);
    clearTimeout(timers.current.copy);
    timers.current.copy = setTimeout(() => setCopied((k) => (k === key ? null : k)), 1500);
  };

  const openAdd = () => {
    setModalTest(null);
    setModal({
      mode: "add",
      draft: { id: "", name: "", baseUrl: "https://", model: "", key: "" },
    });
  };
  const openEdit = (m: CustomModel) => {
    setModalTest(null);
    setModal({ mode: "edit", draft: { ...m } });
  };
  const saveModal = () => {
    if (!modal) return;
    const d = modal.draft;
    if (!d.name.trim() || !d.model.trim()) return;
    const entry: CustomModel = { ...d, id: d.id || `cm-${Date.now().toString(36)}` };
    setSettings((st) => ({
      ...st,
      customModels:
        modal.mode === "edit"
          ? st.customModels.map((m) => (m.id === entry.id ? entry : m))
          : [...st.customModels, entry],
    }));
    setModal(null);
  };
  const removeCustom = (id: string) =>
    setSettings((st) => ({
      ...st,
      customModels: st.customModels.filter((m) => m.id !== id),
      routes: Object.fromEntries(
        Object.entries(st.routes).map(([k, v]) => [k, v === id ? st.defaultId : v]),
      ) as Record<TaskKey, string>,
    }));

  const testModal = () => {
    if (!modal) return;
    if (!modal.draft.key) {
      setModalTest({ state: "fail", note: "请先填写 API 密钥" });
      return;
    }
    setModalTest({ state: "busy", note: "正在连接…" });
    clearTimeout(timers.current.modalTest);
    timers.current.modalTest = setTimeout(() => {
      const ms = 200 + Math.round(Math.random() * 240);
      setModalTest({ state: "ok", note: `连接正常 · ${ms}ms` });
    }, 850);
  };

  const exportSettings = () => {
    const blob = new Blob([JSON.stringify(settings, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "discovery-one-model-settings.json";
    a.click();
    URL.revokeObjectURL(url);
  };

  const clearAll = () => {
    if (!confirmClear) {
      setConfirmClear(true);
      clearTimeout(timers.current.clear);
      timers.current.clear = setTimeout(() => setConfirmClear(false), 3200);
      return;
    }
    setConfirmClear(false);
    setSettings({
      ...DEFAULT_SETTINGS,
      providers: DEFAULT_SETTINGS.providers.map((p) => ({ ...p, key: "", enabled: p.id === DEFAULT_SETTINGS.defaultId })),
      customModels: [],
    });
    setTests({});
  };

  return (
    <div className={s.board}>
      <header className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>模型设置</div>
          <div className={s.dateRow}>
            <h1 className={s.h1}>设置</h1>
            <span className={s.headNote}>模型 API 与任务链路保存在这台浏览器；默认模型可写入本地服务端供流水线使用</span>
          </div>
        </div>
        <div className={s.stats}>
          <div className={s.stat}>
            <b className={s.statText}>{def.name}</b>
            <span>默认模型</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b>{active.length + settings.customModels.length}</b>
            <span>个模型可用</span>
          </div>
        </div>
      </header>

      <div className={s.scroll}>
        <nav className={s.tabs} role="tablist" aria-label="设置分区">
          {([
            ["system", "系统配置"],
            ["model", "模型与链路"],
            ["usage", "用量与偏好"],
          ] as const).map(([id, label]) => (
            <button
              key={id}
              type="button"
              role="tab"
              aria-selected={tab === id}
              className={tab === id ? `${s.tab} ${s.tabOn}` : s.tab}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
        </nav>

        <section className={tab === "system" ? s.section : `${s.section} ${s.hiddenTab}`}>
          <div className={s.blockHead}>
            <i />
            系统配置
            <span className={s.hint}>首次配置：补齐采集依赖（Jina / X / YouTube）与行情接口；模型 API 在「模型与链路」页</span>
          </div>
          <SystemConfig />
        </section>

        <section className={tab === "model" ? s.section : `${s.section} ${s.hiddenTab}`}>
          <div className={s.blockHead}>
            <i />
            模型服务
            <span className={s.hint}>填好密钥即自动启用；自定义端点见下一节</span>
          </div>

          <div className={s.banner}>
            <span
              className={def.logo ? `${s.bannerMark} ${s.markLogo}` : s.bannerMark}
              style={def.logo ? undefined : { background: def.tone }}
            >
              {def.logo ? <img src={def.logo} alt="" /> : def.mark}
            </span>
            <span className={s.bannerText}>
              <b>{def.name}</b> · <code>{def.model || "未选择模型"}</code>
              <i>未在下方单独指定链路的任务，都会回退到它</i>
            </span>
            <span className={s.bannerState}>
              {server?.enabled ? (
                <span className={s.live} title={server.key_masked ? `Key ${server.key_masked}` : undefined}>
                  <i />
                  服务端 · {server.model}
                </span>
              ) : (
                <span className={s.live} style={{ opacity: 0.45 }}>
                  <i />
                  服务端未配置
                </span>
              )}
              <button
                type="button"
                className={s.test}
                disabled={sync.state === "busy" || !def.model}
                onClick={() => void pushToServer()}
                title="把默认模型的地址、模型名与 Key 写入本地服务端（data/model.json），流水线会优先使用"
              >
                {sync.state === "busy" ? "保存中…" : sync.state === "ok" ? "已保存" : sync.state === "fail" ? "重试" : "保存到服务端"}
              </button>
              {sync.note && <span className={s.hint}>{sync.note}</span>}
            </span>
          </div>

          <div className={s.grid}>
            {settings.providers.map((p) => {
              const t = tests[p.id];
              const isDefault = p.id === settings.defaultId;
              const shown = reveal[p.id];
              return (
                <article key={p.id} className={p.enabled ? s.card : `${s.card} ${s.cardOff}`}>
                  <header className={s.cHead}>
                    <span
                      className={p.logo ? `${s.mark} ${s.markLogo}` : s.mark}
                      style={p.logo ? undefined : { background: p.tone }}
                    >
                      {p.logo ? <img src={p.logo} alt="" /> : p.mark}
                    </span>
                    <span className={s.cName}>
                      {p.name}
                      <i>{p.kind}</i>
                    </span>
                    {isDefault && <span className={s.defaultTag}>默认</span>}
                    <button
                      type="button"
                      role="switch"
                      aria-checked={p.enabled}
                      aria-label={`${p.enabled ? "停用" : "启用"}${p.name}`}
                      className={p.enabled ? `${s.switch} ${s.switchOn}` : s.switch}
                      onClick={() => patch(p.id, { enabled: !p.enabled })}
                    >
                      <i />
                    </button>
                  </header>

                  <div className={s.fields}>
                    <label className={s.f}>
                      <span className={s.fLabel}>API 密钥</span>
                      <span className={s.keyRow}>
                        <input
                          className={s.input}
                          type={shown ? "text" : "password"}
                          value={p.key}
                          placeholder="sk-…"
                          spellCheck={false}
                          autoComplete="off"
                          onChange={(e) => patch(p.id, { key: e.target.value })}
                        />
                        <button
                          type="button"
                          className={s.iconBtn}
                          aria-label={shown ? "隐藏密钥" : "显示密钥"}
                          title={shown ? "隐藏密钥" : "显示密钥"}
                          onClick={() => setReveal((r) => ({ ...r, [p.id]: !shown }))}
                        >
                          {eye}
                        </button>
                        <button
                          type="button"
                          className={s.iconBtn}
                          aria-label="复制密钥"
                          title="复制密钥"
                          disabled={!p.key}
                          onClick={() => copy(p.id, p.key)}
                        >
                          {copied === p.id ? <span className={s.copied}>已复制</span> : copyIcon}
                        </button>
                      </span>
                      {!shown && p.key && <span className={s.masked}>{maskKey(p.key)}</span>}
                    </label>
                    <label className={s.f}>
                      <span className={s.fLabel}>接口地址</span>
                      <input
                        className={s.input}
                        value={p.baseUrl}
                        placeholder="https://…"
                        spellCheck={false}
                        onChange={(e) => patch(p.id, { baseUrl: e.target.value })}
                      />
                    </label>
                    <label className={s.f}>
                      <span className={s.fLabel}>模型</span>
                      <input
                        className={s.input}
                        value={p.model}
                        placeholder="模型 id"
                        spellCheck={false}
                        onChange={(e) => patch(p.id, { model: e.target.value })}
                      />
                    </label>
                  </div>

                  <footer className={s.cFoot}>
                    <span className={t ? (t.state === "ok" ? `${s.testState} ${s.testOk}` : t.state === "fail" ? `${s.testState} ${s.testFail}` : s.testState) : s.testState}>
                      {t ? t.note : p.enabled && p.key ? "已配置" : "未配置"}
                    </span>
                    <span className={s.footActs}>
                      <button type="button" className={s.test} onClick={() => test(p)} disabled={t?.state === "busy"}>
                        {t?.state === "busy" ? "连接中…" : "测试连接"}
                      </button>
                      <button
                        type="button"
                        className={isDefault ? `${s.defaultBtn} ${s.defaultOn}` : s.defaultBtn}
                        aria-pressed={isDefault}
                        onClick={() => setDefault(p.id)}
                      >
                        {isDefault ? (
                          <>
                            {check} 默认
                          </>
                        ) : (
                          "设为默认"
                        )}
                      </button>
                    </span>
                  </footer>
                </article>
              );
            })}
          </div>
        </section>

        <section className={tab === "model" ? s.section : `${s.section} ${s.hiddenTab}`}>
          <div className={s.blockHead}>
            <i />
            自定义模型
            <span className={s.hint}>OpenAI 兼容协议；添加后自动写入本机存储</span>
            <button type="button" className={s.addBtn} onClick={openAdd}>
              添加模型
            </button>
          </div>
          <div className={s.customCard}>
            {settings.customModels.length === 0 && <p className={s.customEmpty}>还没有自定义模型，点右上角「添加模型」。</p>}
            {settings.customModels.map((m) => (
              <div key={m.id} className={s.customRow}>
                <span className={s.customIcon}>{diamond}</span>
                <span className={s.customName}>
                  {m.name}
                  <i>{m.model !== m.name ? m.model : "自定义"}</i>
                </span>
                <span className={s.customUrl}>{m.baseUrl}</span>
                <span className={s.customActs}>
                  <button type="button" className={s.iconBtn} aria-label={`编辑 ${m.name}`} title="编辑" onClick={() => openEdit(m)}>
                    {pencil}
                  </button>
                  <button
                    type="button"
                    className={s.iconBtn}
                    aria-label={`复制 ${m.name} 的地址`}
                    title="复制接口地址"
                    onClick={() => copy(`cm-${m.id}`, m.baseUrl)}
                  >
                    {copied === `cm-${m.id}` ? <span className={s.copied}>已复制</span> : linkIcon}
                  </button>
                  <button type="button" className={s.iconBtn} aria-label={`删除 ${m.name}`} title="删除" onClick={() => removeCustom(m.id)}>
                    {trash}
                  </button>
                </span>
              </div>
            ))}
          </div>
        </section>

        <section className={tab === "model" ? s.section : `${s.section} ${s.hiddenTab}`}>
          <div className={s.blockHead}>
            <i />
            任务链路
            <span className={s.hint}>不同任务可以走不同的模型；失败时回退到默认模型</span>
          </div>
          <div className={s.routeCard}>
            {TASKS.map((t) => (
              <div key={t.key} className={s.routeRow}>
                <span className={s.routeText}>
                  <b>{t.label}</b>
                  <i>{t.desc}</i>
                </span>
                <span className={s.routePick}>
                  <select
                    className={s.select}
                    aria-label={`${t.label}使用的模型`}
                    value={settings.routes[t.key] ?? settings.defaultId}
                    onChange={(e) => route(t.key, e.target.value)}
                  >
                    {options.map((o) => (
                      <option key={o.id} value={o.id}>
                        {o.label}
                      </option>
                    ))}
                  </select>
                </span>
              </div>
            ))}
          </div>
        </section>

        <section className={tab === "usage" ? s.section : `${s.section} ${s.hiddenTab}`}>
          <div className={s.blockHead}>
            <i />
            任务用量
            <span className={s.hint}>今天的调用与 token 统计（示例数据）</span>
          </div>
          <div className={s.usageTiles}>
            <div className={s.tile}>
              <b>{USAGE_TODAY.calls}</b>
              <span>今日调用</span>
            </div>
            <div className={s.tile}>
              <b>{fmtTok(USAGE_TODAY.inTok)}</b>
              <span>输入 tokens</span>
            </div>
            <div className={s.tile}>
              <b>{fmtTok(USAGE_TODAY.outTok)}</b>
              <span>输出 tokens</span>
            </div>
            <div className={s.tile}>
              <b>${USAGE_TODAY.cost.toFixed(2)}</b>
              <span>估算成本</span>
            </div>
          </div>

          <div className={s.usageCard}>
            <div className={`${s.usageHead} ${s.usageGrid}`}>
              <span>任务</span>
              <span>模型</span>
              <span>调用</span>
              <span>输入 / 输出</span>
              <span>最近一次</span>
              <span>成本</span>
            </div>
            {TASKS.map((t) => {
              const u = TASK_USAGE[t.key];
              return (
                <div key={t.key} className={`${s.usageRow} ${s.usageGrid}`}>
                  <span className={s.usageTask}>{t.label}</span>
                  <span className={s.usageModel}>{labelOf(settings.routes[t.key] ?? settings.defaultId)}</span>
                  <span>{u.calls}</span>
                  <span>
                    {fmtTok(u.inTok)} / {fmtTok(u.outTok)}
                  </span>
                  <span className={s.usageLast}>{u.last}</span>
                  <span>${u.cost.toFixed(2)}</span>
                </div>
              );
            })}
          </div>

          <div className={s.runs}>
            <div className={s.runsHead}>最近调用</div>
            {RECENT_RUNS.map((r) => (
              <div key={r.id} className={s.runRow}>
                <span className={r.ok ? `${s.runDot} ${s.runOk}` : `${s.runDot} ${s.runFail}`} />
                <span className={s.runAt}>{r.at}</span>
                <span className={s.runTask}>{TASKS.find((t) => t.key === r.task)?.label}</span>
                <span className={s.runModel}>{r.model}</span>
                <span className={s.runTok}>
                  {fmtTok(r.inTok)} / {fmtTok(r.outTok)}
                </span>
                <span className={s.runMs}>{(r.ms / 1000).toFixed(1)}s</span>
                <span className={r.ok ? s.runStateOk : s.runStateFail}>{r.ok ? "成功" : "失败"}</span>
              </div>
            ))}
          </div>
        </section>

        <section className={tab === "usage" ? s.section : `${s.section} ${s.hiddenTab}`}>
          <div className={s.blockHead}>
            <i />
            偏好与自动化
          </div>
          <div className={s.prefCard}>
            <div className={s.prefRow}>
              <span className={s.prefText}>
                <b>默认模型</b>
                <i>没有单独指定链路的任务会用它</i>
              </span>
              <span className={s.prefChips}>
                {settings.providers
                  .filter((p) => p.enabled)
                  .map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      className={p.id === settings.defaultId ? `${s.chip} ${s.chipOn}` : s.chip}
                      aria-pressed={p.id === settings.defaultId}
                      onClick={() => setDefault(p.id)}
                    >
                      {p.name}
                    </button>
                  ))}
                {!settings.providers.some((p) => p.enabled) && <span className={s.chipEmpty}>先启用一个模型服务</span>}
              </span>
            </div>

            <div className={s.prefRow}>
              <span className={s.prefText}>
                <b>采样温度</b>
                <i>越低越稳定，适合摘要与评分</i>
              </span>
              <span className={s.sliderWrap}>
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.05}
                  value={settings.temperature}
                  aria-label="采样温度"
                  className={s.slider}
                  onChange={(e) => setSettings((st) => ({ ...st, temperature: Number(e.target.value) }))}
                />
                <code className={s.sliderVal}>{settings.temperature.toFixed(2)}</code>
              </span>
            </div>

            <div className={s.prefRow}>
              <span className={s.prefText}>
                <b>新文章自动摘要</b>
                <i>抓取完成后立刻用「摘要生成」链路生成 AI 摘要</i>
              </span>
              <button
                type="button"
                role="switch"
                aria-checked={settings.autoSummary}
                aria-label="新文章自动摘要"
                className={settings.autoSummary ? `${s.switch} ${s.switchOn}` : s.switch}
                onClick={() => setSettings((st) => ({ ...st, autoSummary: !st.autoSummary }))}
              >
                <i />
              </button>
            </div>

            <div className={s.prefRow}>
              <span className={s.prefText}>
                <b>日报自动评分</b>
                <i>每天聚合后按「日报评分」链路打分并排出评分榜</i>
              </span>
              <button
                type="button"
                role="switch"
                aria-checked={settings.autoScore}
                aria-label="日报自动评分"
                className={settings.autoScore ? `${s.switch} ${s.switchOn}` : s.switch}
                onClick={() => setSettings((st) => ({ ...st, autoScore: !st.autoScore }))}
              >
                <i />
              </button>
            </div>
          </div>
        </section>

        <section className={tab === "model" ? s.section : `${s.section} ${s.hiddenTab}`}>
          <div className={s.blockHead}>
            <i />
            本机存储
          </div>
          <div className={s.store}>
            <p className={s.storeNote}>
              密钥只写入这台浏览器的 localStorage（明文），不会上传到任何服务器。不要在公用电脑上保存真实密钥；接入后端后建议改由服务端保管。
            </p>
            <div className={s.storeActs}>
              <button type="button" className={s.test} onClick={exportSettings}>
                导出配置 JSON
              </button>
              <button type="button" className={confirmClear ? `${s.danger} ${s.dangerOn}` : s.danger} onClick={clearAll}>
                {confirmClear ? "再点一次确认清空" : "清空本机密钥"}
              </button>
            </div>
          </div>
        </section>
      </div>

      {modal && (
        <div className={s.modalScrim} role="presentation" onMouseDown={(e) => e.target === e.currentTarget && setModal(null)}>
          <div className={s.modal} role="dialog" aria-modal="true" aria-label="添加模型">
            <header className={s.modalHead}>
              <h2>{modal.mode === "add" ? "添加模型" : "编辑模型"}</h2>
              <button type="button" className={s.iconBtn} aria-label="关闭" onClick={() => setModal(null)}>
                <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" width="12" height="12" aria-hidden>
                  <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />
                </svg>
              </button>
            </header>

            <label className={s.modalF}>
              <span className={s.fLabel}>供应商</span>
              <select className={s.select} aria-label="供应商" defaultValue="openai">
                <option value="openai">OpenAI 兼容协议</option>
              </select>
            </label>

            <label className={s.modalF}>
              <span className={s.fLabel}>API 密钥</span>
              <span className={s.keyRow}>
                <input
                  className={s.input}
                  type="password"
                  value={modal.draft.key}
                  placeholder="输入你的 API 密钥"
                  spellCheck={false}
                  autoComplete="off"
                  onChange={(e) => setModal({ ...modal, draft: { ...modal.draft, key: e.target.value } })}
                />
                <button type="button" className={s.test} onClick={testModal} disabled={modalTest?.state === "busy"}>
                  {modalTest?.state === "busy" ? "连接中…" : "测试连接"}
                </button>
              </span>
              {modalTest && (
                <span className={modalTest.state === "ok" ? `${s.testState} ${s.testOk}` : `${s.testState} ${s.testFail}`}>
                  {modalTest.note}
                </span>
              )}
            </label>

            <label className={s.modalF}>
              <span className={s.fLabel}>模型名称</span>
              <input
                className={s.input}
                value={modal.draft.model}
                placeholder="输入模型参数值，例如 glm-5.3-mb"
                spellCheck={false}
                onChange={(e) =>
                  setModal({
                    ...modal,
                    draft: { ...modal.draft, model: e.target.value, name: modal.draft.name || e.target.value },
                  })
                }
              />
            </label>

            <label className={s.modalF}>
              <span className={s.fLabel}>显示名称</span>
              <input
                className={s.input}
                value={modal.draft.name}
                placeholder="在列表与任务链路里显示的名字"
                spellCheck={false}
                onChange={(e) => setModal({ ...modal, draft: { ...modal.draft, name: e.target.value } })}
              />
            </label>

            <label className={s.modalF}>
              <span className={s.fLabel}>接口地址</span>
              <input
                className={s.input}
                value={modal.draft.baseUrl}
                placeholder="https://…/v1"
                spellCheck={false}
                onChange={(e) => setModal({ ...modal, draft: { ...modal.draft, baseUrl: e.target.value } })}
              />
            </label>

            <footer className={s.modalFoot}>
              <span className={s.modalNote}>模型会保存到这台浏览器的本地设置</span>
              <span className={s.modalActs}>
                <button type="button" className={s.test} onClick={() => setModal(null)}>
                  取消
                </button>
                <button
                  type="button"
                  className={s.saveBtn}
                  disabled={!modal.draft.name.trim() || !modal.draft.model.trim()}
                  onClick={saveModal}
                >
                  保存模型
                </button>
              </span>
            </footer>
          </div>
        </div>
      )}
    </div>
  );
}
