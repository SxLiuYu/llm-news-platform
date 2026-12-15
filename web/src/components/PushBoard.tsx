import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { SnapshotMeta } from "../data/snapshot";
import { apiGet, apiPost, getAdminToken, needsToken, setAdminToken } from "../lib/api";
import {
  DELIVERY_CHANNELS,
  SCHEDULES,
  lastLabel,
  type DeliveryChannelDef,
  type DeliveryLog,
  type DeliveryState,
} from "../push";
import s from "./PushBoard.module.css";

/** each brand's picture sits differently inside the tile: the tile crops, pads or zooms it to the same weight */
const MARK_IMG: Record<string, string | undefined> = {
  feishu: s.markFeishu,
  dingtalk: s.markDing,
  wecom: s.markWecom,
};

const NAV_ICONS: Record<string, string> = {
  search_signals: "按频道 / 地区 / 主题 / 时间检索信号",
  get_signal: "读取一条信号的摘要与频道归属",
  list_channels: "列出频道及信号数量",
  get_channel: "读取一个频道的最新信号",
  stats: "按频道 / 地区 / 类型 / 主题聚合计数",
  list_sources: "列出信源与抓取状态",
  get_brief: "读取最新日报或周报",
  list_briefs: "列出最近的日报与周报",
  list_entities: "列出词表实体与信号数量",
  get_tracked_entity: "读取一个实体的最新信号",
};

const eye = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="13" height="13" aria-hidden>
    <path d="M1.8 8s2.2-3.6 6.2-3.6S14.2 8 14.2 8s-2.2 3.6-6.2 3.6S1.8 8 1.8 8z" />
    <circle cx="8" cy="8" r="1.7" />
  </svg>
);
const mailIcon = (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <rect x="2.8" y="4.6" width="14.4" height="10.8" rx="2.2" />
    <path d="m3.6 6 6.4 5 6.4-5" />
  </svg>
);
const hookIcon = (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <circle cx="5" cy="5" r="2" />
    <circle cx="15" cy="5" r="2" />
    <circle cx="10" cy="15" r="2" />
    <path d="M6.6 6.2 9 13.2M13.4 6.2 11 13.2" />
  </svg>
);
const mcpIcon = (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <path d="M7.5 4v5.2a2.5 2.5 0 0 1-2.5 2.5H4" />
    <path d="M12.5 4v5.2a2.5 2.5 0 0 0 2.5 2.5h1" />
    <path d="M7.5 4h-.01M12.5 4h-.01M10 12v4" />
    <circle cx="10" cy="17" r="0.8" />
  </svg>
);
const skillIcon = (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <path d="M10 3.2l1.6 3.5 3.8.5-2.8 2.6.8 3.8-3.4-1.9-3.4 1.9.8-3.8-2.8-2.6 3.8-.5z" />
    <path d="M10 14.6v2.2M7.2 15.6h5.6" opacity="0.6" />
  </svg>
);
const rssIcon = (
  <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" width="14" height="14" aria-hidden>
    <circle cx="5" cy="15" r="1.3" />
    <path d="M4 9.4A6.6 6.6 0 0 1 10.6 16M4 4.6A11.4 11.4 0 0 1 15.4 16" />
  </svg>
);
const copyIcon = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="13" height="13" aria-hidden>
    <rect x="5.5" y="5.5" width="8" height="8" rx="1.6" />
    <path d="M10.5 5.5V3.9A1.4 1.4 0 0 0 9.1 2.5H3.9A1.4 1.4 0 0 0 2.5 3.9v5.2a1.4 1.4 0 0 0 1.4 1.4h1.6" />
  </svg>
);
const pencilIcon = (
  <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" width="13" height="13" aria-hidden>
    <path d="M11.2 2.6a1.6 1.6 0 0 1 2.2 2.2l-7.1 7.1-2.9.7.7-2.9z" />
  </svg>
);

const emptyStates = () =>
  Object.fromEntries(
    DELIVERY_CHANNELS.map((d) => [d.id, { id: d.id, enabled: false, config: {}, last: null }]),
  ) as Record<string, DeliveryState>;

const fromSnapshot = (snap: SnapshotMeta | null): Record<string, DeliveryState> => {
  const states = emptyStates();
  for (const ch of snap?.delivery?.channels ?? []) {
    states[ch.id] = {
      id: ch.id,
      enabled: ch.enabled,
      config: ch.config ?? {},
      last: ch.last ?? null,
    };
  }
  return states;
};

const origin = () => (typeof window === "undefined" ? "" : window.location.origin);

/** 推送 & 接口: outbound channels with their real config, and the inbound MCP / Skill endpoints */
export function PushBoard({ snap }: { snap: SnapshotMeta | null }) {
  const [states, setStates] = useState<Record<string, DeliveryState>>(() => fromSnapshot(snap));
  const [logs, setLogs] = useState<DeliveryLog[]>([]);
  const [live, setLive] = useState(false);
  const [tokenNeeded, setTokenNeeded] = useState(false);
  const [tokenDraft, setTokenDraft] = useState(getAdminToken());
  const [schedule, setSchedule] = useState(0);
  const [reveal, setReveal] = useState<Record<string, boolean>>({});
  const [copied, setCopied] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [pushing, setPushing] = useState(false);
  const [editing, setEditing] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState<string | null>(null);
  const [toast, setToast] = useState("");
  const timers = useRef<Record<string, ReturnType<typeof setTimeout>>>({});

  const defs = DELIVERY_CHANNELS;
  const channels = useMemo(() => defs.map((d) => ({ def: d, state: states[d.id] })), [defs, states]);
  const enabled = channels.filter((c) => c.state.enabled);
  const total = channels.length;

  useEffect(() => {
    // the snapshot may arrive after first paint; it only fills what the API has not
    setStates((prev) => {
      const seeded = fromSnapshot(snap);
      return Object.fromEntries(defs.map((d) => [d.id, prev[d.id]?.config !== undefined && live ? prev[d.id]! : seeded[d.id]!]));
    });
  }, [snap, defs, live]);

  const flash = (message: string) => {
    setToast(message);
    clearTimeout(timers.current.toast);
    timers.current.toast = setTimeout(() => setToast(""), 3200);
  };

  const applyPanel = (list: DeliveryState[]) => {
    setStates(Object.fromEntries(list.map((c) => [c.id, c])));
  };

  const loadPanel = useCallback(async () => {
    try {
      const panel = await apiGet<{ channels: DeliveryState[] }>("/api/delivery");
      applyPanel(panel.channels);
      setLive(true);
      setTokenNeeded(false);
      try {
        const history = await apiGet<{ logs: DeliveryLog[] }>("/api/delivery/logs?limit=8");
        setLogs(history.logs);
      } catch {
        /* the log strip is optional */
      }
    } catch (err) {
      setLive(false);
      if (needsToken(err)) setTokenNeeded(true);
    }
  }, []);

  useEffect(() => {
    void loadPanel();
  }, [loadPanel]);

  const applyToken = () => {
    setAdminToken(tokenDraft);
    void loadPanel().then(() => flash(tokenDraft.trim() ? "令牌已保存" : "令牌已清除"));
  };

  const toggle = async (def: DeliveryChannelDef) => {
    const cur = states[def.id];
    const next = !cur.enabled;
    setStates((m) => ({ ...m, [def.id]: { ...cur, enabled: next } }));
    try {
      const panel = await apiPost<{ channels: DeliveryState[] }>(`/api/delivery/${def.id}/config`, {
        enabled: next,
      });
      applyPanel(panel.channels);
      setLive(true);
    } catch (err) {
      setStates((m) => ({ ...m, [def.id]: cur }));
      if (needsToken(err)) setTokenNeeded(true);
      flash(err instanceof Error ? err.message : "保存失败");
    }
  };

  const saveField = async (def: DeliveryChannelDef, key: string) => {
    const draftKey = `${def.id}:${key}`;
    if (!(draftKey in editing)) return;
    const value = editing[draftKey]!;
    setSaving(draftKey);
    try {
      const panel = await apiPost<{ channels: DeliveryState[] }>(`/api/delivery/${def.id}/config`, {
        config: { [key]: value },
      });
      applyPanel(panel.channels);
      setEditing((m) => {
        const next = { ...m };
        delete next[draftKey];
        return next;
      });
      setLive(true);
      const field = def.fields.find((f) => f.key === key);
      flash(value ? `已保存 ${def.name} · ${key}` : field?.secret ? `${def.name} · ${key} 保持不变` : `${def.name} · ${key} 已清空`);
    } catch (err) {
      if (needsToken(err)) setTokenNeeded(true);
      flash(err instanceof Error ? err.message : "保存失败");
    } finally {
      setSaving(null);
    }
  };

  const copy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try {
        document.execCommand("copy");
      } catch {
        /* clipboard blocked: the button still flashes */
      }
      ta.remove();
    }
    setCopied(key);
    clearTimeout(timers.current[key]);
    timers.current[key] = setTimeout(() => setCopied((k) => (k === key ? null : k)), 1500);
  };

  const sendTest = async (def: DeliveryChannelDef) => {
    setBusy(def.id);
    try {
      const result = await apiPost<{ status: string; detail?: string }>(`/api/delivery/${def.id}/test`);
      const ok = result.status === "ok";
      flash(ok ? `${def.name} 测试发送成功` : `${def.name} 发送失败：${result.detail ?? ""}`.slice(0, 80));
    } catch (err) {
      if (needsToken(err)) setTokenNeeded(true);
      flash(err instanceof Error ? err.message : "发送失败");
    } finally {
      setBusy(null);
      void loadPanel();
    }
  };

  const pushNow = async () => {
    if (!enabled.length || pushing) return;
    setPushing(true);
    try {
      const result = await apiPost<{ results: { channel: string; status: string }[] }>("/api/delivery/push");
      const ok = result.results.filter((r) => r.status === "ok").length;
      const failed = result.results.length - ok;
      flash(failed ? `已推送 ${result.results.length} 个渠道 · 成功 ${ok} / 失败 ${failed}` : `已推送到 ${ok} 个渠道`);
    } catch (err) {
      if (needsToken(err)) setTokenNeeded(true);
      flash(err instanceof Error ? err.message : "推送失败");
    } finally {
      setPushing(false);
      void loadPanel();
    }
  };

  // the inbound endpoints, from the snapshot when present
  const mcpEndpoint = snap?.mcp?.endpoint ? `${origin()}${snap.mcp.endpoint}` : `${origin()}/mcp`;
  const rssEndpoint = `${origin()}/rss.xml`;
  const mcpTools = snap?.mcp?.tools ?? [];
  const skill = snap?.skill ?? null;
  const mcp = JSON.stringify(
    { mcpServers: { "discovery-one": { url: mcpEndpoint } } },
    null,
    2,
  );

  return (
    <div className={s.board}>
      <header className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>推送与接口</div>
          <div className={s.dateRow}>
            <h1 className={s.h1}>推送 &amp; 接口</h1>
            <span className={s.headNote}>把每日日报送到外部渠道，也把大模型资讯平台接入你的智能体</span>
          </div>
        </div>
        <div className={s.stats}>
          <div className={s.stat}>
            <b>{enabled.length}</b>
            <span>/ {total} 渠道启用</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b className={s.statText}>{live ? "本地 API" : "快照"}</b>
            <span>配置来源</span>
          </div>
        </div>
      </header>

      <div className={s.scroll}>
        <section className={s.section}>
          <div className={s.blockHead}>
            <i />
            推送渠道
            <span className={s.hint}>
              {live ? "配置保存在本地服务端，测试与推送会真实发送" : "离线：未连上本地 API，当前是快照数据，不能写入"}
            </span>
          </div>

          {tokenNeeded && (
            <div className={s.tokenRow}>
              <span className={s.hint}>需要管理令牌（ADMIN_TOKEN，首次启动时打印在 API 日志里）</span>
              <input
                type="password"
                className={s.tokenInput}
                value={tokenDraft}
                placeholder="粘贴管理令牌"
                onChange={(e) => setTokenDraft(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") applyToken();
                }}
              />
              <button type="button" className={s.segBtn} onClick={applyToken}>
                保存
              </button>
            </div>
          )}

          <div className={s.toolsRow}>
            <div className={s.seg} role="group" aria-label="推送时间">
              {SCHEDULES.map((label, i) => (
                <button
                  key={label}
                  type="button"
                  className={i === schedule ? `${s.segBtn} ${s.segOn}` : s.segBtn}
                  aria-pressed={i === schedule}
                  title="本机偏好，调度时间以服务端 CronJob 为准"
                  onClick={() => setSchedule(i)}
                >
                  {label}
                </button>
              ))}
            </div>
            <button type="button" className={s.pushNow} disabled={!live || !enabled.length || pushing} onClick={pushNow}>
              {pushing ? "推送中…" : "推送今日日报"}
            </button>
          </div>

          <div className={s.grid}>
            {channels.map(({ def: ch, state }) => (
              <article key={ch.id} className={state.enabled ? s.card : `${s.card} ${s.cardOff}`}>
                <header className={s.cHead}>
                  <span
                    className={ch.logo ? `${s.mark} ${s.markLogo}` : s.mark}
                    style={ch.logo ? undefined : { background: ch.tone }}
                  >
                    {ch.logo ? (
                      <img className={[s.markImg, MARK_IMG[ch.id]].filter(Boolean).join(" ")} src={ch.logo} alt="" />
                    ) : ch.id === "email" ? (
                      mailIcon
                    ) : (
                      hookIcon
                    )}
                  </span>
                  <span className={s.cName}>
                    {ch.name}
                    <i>{ch.kind}</i>
                  </span>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={state.enabled}
                    aria-label={`${state.enabled ? "停用" : "启用"}${ch.name}`}
                    className={state.enabled ? `${s.switch} ${s.switchOn}` : s.switch}
                    disabled={!live}
                    onClick={() => void toggle(ch)}
                  >
                    <i />
                  </button>
                </header>
                <p className={s.desc}>{ch.desc}</p>
                <div className={s.fields}>
                  {ch.fields.map((f) => {
                    const key = `${ch.id}-${f.key}`;
                    const draftKey = `${ch.id}:${f.key}`;
                    const stored = state.config[f.key] ?? "";
                    // the server only returns a masked snippet for secrets, so
                    // hidden means bullets and "reveal" shows that masked hint
                    const shown = reveal[key] || !f.secret;
                    const isEditing = draftKey in editing;
                    return (
                      <div key={key} className={s.field}>
                        <span className={s.fLabel}>{f.label}</span>
                        {isEditing ? (
                          <input
                            className={s.editInput}
                            type={f.secret ? "password" : "text"}
                            value={editing[draftKey]}
                            placeholder={stored && f.secret ? "留空保持不变" : ""}
                            onChange={(e) => setEditing((m) => ({ ...m, [draftKey]: e.target.value }))}
                            onKeyDown={(e) => {
                              if (e.key === "Enter") void saveField(ch, f.key);
                              if (e.key === "Escape")
                                setEditing((m) => {
                                  const next = { ...m };
                                  delete next[draftKey];
                                  return next;
                                });
                            }}
                          />
                        ) : (
                          <code className={s.fValue} title={shown ? stored : "已隐藏"}>
                            {!stored ? "未配置" : shown ? stored : "••••••"}
                          </code>
                        )}
                        <span className={s.fActs}>
                          {isEditing ? (
                            <button
                              type="button"
                              className={s.iconBtn}
                              aria-label="保存"
                              title="保存"
                              disabled={saving === draftKey}
                              onClick={() => void saveField(ch, f.key)}
                            >
                              <span className={s.copied}>{saving === draftKey ? "…" : "保存"}</span>
                            </button>
                          ) : (
                            <>
                              {f.secret && stored && (
                                <button
                                  type="button"
                                  className={s.iconBtn}
                                  aria-label={shown ? "隐藏密钥" : "显示已保存片段"}
                                  title={shown ? "隐藏密钥" : "显示已保存片段"}
                                  onClick={() => setReveal((r) => ({ ...r, [key]: !shown }))}
                                >
                                  {eye}
                                </button>
                              )}
                              <button
                                type="button"
                                className={s.iconBtn}
                                aria-label={`编辑${f.label}`}
                                title={`编辑${f.label}`}
                                disabled={!live}
                                onClick={() => setEditing((m) => ({ ...m, [draftKey]: "" }))}
                              >
                                {pencilIcon}
                              </button>
                              {stored && !f.secret && (
                                <button
                                  type="button"
                                  className={s.iconBtn}
                                  aria-label={`复制${f.label}`}
                                  title={`复制${f.label}`}
                                  onClick={() => void copy(key, stored)}
                                >
                                  {copied === key ? <span className={s.copied}>已复制</span> : copyIcon}
                                </button>
                              )}
                            </>
                          )}
                        </span>
                      </div>
                    );
                  })}
                </div>
                <footer className={s.cFoot}>
                  <span className={s.last}>{lastLabel(state.last)}</span>
                  <button
                    type="button"
                    className={s.test}
                    disabled={!live || !state.enabled || busy === ch.id}
                    onClick={() => void sendTest(ch)}
                  >
                    {busy === ch.id ? "发送中…" : "发送测试"}
                  </button>
                </footer>
              </article>
            ))}
          </div>

          {logs.length > 0 && (
            <div className={s.logStrip}>
              {logs.slice(0, 6).map((log) => (
                <span key={log.log_id} className={log.status === "ok" ? s.logOk : s.logFail}>
                  {DEF_NAME(log.channel)} · {log.kind === "test" ? "测试" : log.kind === "manual" ? "手动" : log.kind} ·{" "}
                  {log.status === "ok" ? "成功" : "失败"}
                </span>
              ))}
            </div>
          )}
        </section>

        <section className={s.section}>
          <div className={s.blockHead}>
            <i />
            外部接口
            <span className={s.hint}>MCP 服务器与 Agent Skill，同一份日报数据</span>
          </div>
          <div className={s.connect}>
            <article className={s.card}>
              <header className={s.cHead}>
                <span className={s.mark} style={{ background: "#111111" }}>
                  {mcpIcon}
                </span>
                <span className={s.cName}>
                  MCP Server
                  <i>Model Context Protocol</i>
                </span>
                <span className={s.live}>
                  <i />
                  {live ? "在线" : "静态"}
                </span>
              </header>
              <p className={s.desc}>把日报、信号源与频道暴露给支持 MCP 的客户端，工具调用直接返回结构化数据。</p>
              <div className={s.fields}>
                <div className={s.field}>
                  <span className={s.fLabel}>接口地址</span>
                  <code className={s.fValue}>{mcpEndpoint}</code>
                  <span className={s.fActs}>
                    <button
                      type="button"
                      className={s.iconBtn}
                      aria-label="复制 MCP 地址"
                      onClick={() => void copy("mcp-endpoint", mcpEndpoint)}
                    >
                      {copied === "mcp-endpoint" ? <span className={s.copied}>已复制</span> : copyIcon}
                    </button>
                  </span>
                </div>
              </div>
              {mcpTools.length > 0 && (
                <ul className={s.tools}>
                  {mcpTools.map((t) => (
                    <li key={t.name}>
                      <code>{t.name}</code>
                      <span>{NAV_ICONS[t.name] ?? t.desc}</span>
                    </li>
                  ))}
                </ul>
              )}
              <div className={s.codeWrap}>
                <button
                  type="button"
                  className={s.codeCopy}
                  aria-label="复制 MCP 配置"
                  onClick={() => void copy("mcp-snippet", mcp)}
                >
                  {copied === "mcp-snippet" ? "已复制" : "复制配置"}
                </button>
                <pre className={s.code}>{mcp}</pre>
              </div>
            </article>

            <article className={s.card}>
              <header className={s.cHead}>
                <span className={s.mark} style={{ background: "#7a6bd0" }}>
                  {skillIcon}
                </span>
                <span className={s.cName}>
                  Agent Skill
                  <i>
                    {skill?.name ?? "discovery-one"} · {skill?.version ?? "snapshot"}
                  </i>
                </span>
                <span className={s.live}>
                  <i />
                  可用
                </span>
              </header>
              <p className={s.desc}>一个可直接安装的 Agent Skill：让智能体读取今日日报，并把摘要转发到指定渠道。</p>
              <div className={s.fields}>
                <div className={s.field}>
                  <span className={s.fLabel}>接口地址</span>
                  <code className={s.fValue}>{`${origin()}${skill?.endpoint ?? "/api/skill/manifest"}`}</code>
                  <span className={s.fActs}>
                    <button
                      type="button"
                      className={s.iconBtn}
                      aria-label="复制 Skill 地址"
                      onClick={() => void copy("skill-endpoint", `${origin()}${skill?.endpoint ?? "/api/skill/manifest"}`)}
                    >
                      {copied === "skill-endpoint" ? <span className={s.copied}>已复制</span> : copyIcon}
                    </button>
                  </span>
                </div>
              </div>
              <ul className={s.scopes}>
                {(skill?.scopes ?? ["daily:read", "sources:read", "push:send"]).map((sc) => (
                  <li key={sc}>{sc}</li>
                ))}
              </ul>
            </article>

            <article className={s.card}>
              <header className={s.cHead}>
                <span className={s.mark} style={{ background: "#f26522" }}>
                  {rssIcon}
                </span>
                <span className={s.cName}>
                  RSS 订阅
                  <i>RSS 2.0 · 最新 50 条</i>
                </span>
                <span className={s.live}>
                  <i />
                  可用
                </span>
              </header>
              <p className={s.desc}>把最新资讯以标准 RSS 2.0 输出，加入任意阅读器订阅；包含中文标题与摘要，链接只保留 http/https。</p>
              <div className={s.fields}>
                <div className={s.field}>
                  <span className={s.fLabel}>订阅地址</span>
                  <code className={s.fValue}>{rssEndpoint}</code>
                  <span className={s.fActs}>
                    <button
                      type="button"
                      className={s.iconBtn}
                      aria-label="复制 RSS 地址"
                      onClick={() => void copy("rss-endpoint", rssEndpoint)}
                    >
                      {copied === "rss-endpoint" ? <span className={s.copied}>已复制</span> : copyIcon}
                    </button>
                  </span>
                </div>
              </div>
            </article>
          </div>
        </section>

        <p className={s.note}>
          {live
            ? "写操作使用本机保存的管理令牌（只存在这台浏览器），配置与发送记录都在本地服务端。"
            : "当前展示的是快照数据：启动本地 API（make api）后，这里可以真实保存配置、发送测试和推送日报。"}
        </p>
      </div>

      {toast && <div className={s.toast}>{toast}</div>}
    </div>
  );
}

function DEF_NAME(id: string): string {
  return DELIVERY_CHANNELS.find((d) => d.id === id)?.name ?? id;
}
