/** 推送 & 接入: the outbound channels the daily report goes to, and the ways an agent comes in.
 *
 * Channel identity (name, mark, copy, field labels) is static; values, enable
 * state and the last send come from `/api/delivery` (and the snapshot as the
 * offline fallback).
 */

export type FieldDef = {
  /** config key stored in `delivery_config.config` on the server */
  key: string;
  label: string;
  secret?: boolean;
};

export type DeliveryChannelDef = {
  id: string;
  name: string;
  mark: string;
  tone: string;
  kind: string;
  logo?: string;
  desc: string;
  fields: FieldDef[];
};

/** the last send recorded by the server for one channel */
export type LastSend = {
  kind: string | null;
  status: string | null;
  detail: string | null;
  created_at: number | null;
};

/** what the server holds for one channel: GET /api/delivery, masked secrets */
export type DeliveryState = {
  id: string;
  enabled: boolean;
  config: Record<string, string>;
  last: LastSend | null;
};

export type DeliveryLog = {
  log_id: string;
  channel: string;
  kind: string;
  status: string;
  detail: string;
  created_at: number;
};

export const DELIVERY_CHANNELS: DeliveryChannelDef[] = [
  {
    id: "feishu",
    name: "飞书",
    mark: "飞",
    tone: "#3370ff",
    logo: "logos/feishu.png",
    kind: "自建应用机器人",
    desc: "日报以富文本卡片发送到指定群聊。需要自建应用的消息发送权限。",
    fields: [
      { key: "app_id", label: "App ID" },
      { key: "app_secret", label: "App Secret", secret: true },
      { key: "chat_id", label: "群 chat_id" },
    ],
  },
  {
    id: "dingtalk",
    name: "钉钉",
    mark: "钉",
    tone: "#1677ff",
    logo: "logos/dingtalk_glyph.png",
    kind: "群机器人",
    desc: "按 Markdown 模板推送，标题、评分榜与摘要同一条消息。支持加签。",
    fields: [
      { key: "webhook", label: "Webhook", secret: true },
      { key: "secret", label: "加签密钥", secret: true },
    ],
  },
  {
    id: "wecom",
    name: "企业微信",
    mark: "企",
    tone: "#2b7fff",
    logo: "logos/wecom.png",
    kind: "群机器人",
    desc: "发送到部门群，可附带日报条目在站点内的链接。",
    fields: [{ key: "webhook", label: "Webhook", secret: true }],
  },
  {
    id: "email",
    name: "邮件",
    mark: "邮",
    tone: "#6b7280",
    kind: "SMTP",
    desc: "每日日报以 HTML 邮件发给订阅成员，排版与日报页一致。",
    fields: [
      { key: "smtp_host", label: "SMTP 主机" },
      { key: "smtp_port", label: "端口" },
      { key: "smtp_user", label: "用户名" },
      { key: "smtp_password", label: "密码", secret: true },
      { key: "smtp_from", label: "发件人" },
      { key: "smtp_to", label: "收件人" },
    ],
  },
  {
    id: "webhook",
    name: "通用 Webhook",
    mark: "{}",
    tone: "#111111",
    kind: "POST JSON",
    desc: "把日报的 JSON 结构原样 POST 给你的服务，可带 Bearer Token。",
    fields: [
      { key: "endpoint", label: "接口地址" },
      { key: "token", label: "Bearer Token", secret: true },
    ],
  },
];

export const SCHEDULES = ["每日 08:30", "每日 18:00", "周一 09:00"] as const;

/** what the snapshot carries for the delivery panel */
export type SnapshotDelivery = {
  channels: {
    id: string;
    name: string;
    enabled: boolean;
    config?: Record<string, string>;
    last?: LastSend | null;
  }[];
};

/** one channel-state row per defined channel, server rows overriding the snapshot */
export function mergeDelivery(defs: DeliveryChannelDef[], states: DeliveryState[]): DeliveryState[] {
  const byId = new Map(states.map((s) => [s.id, s]));
  return defs.map(
    (d) => byId.get(d.id) ?? { id: d.id, enabled: false, config: {}, last: null },
  );
}

export const maskKey = (v: string) => (v.length <= 10 ? "••••••" : `${v.slice(0, 6)}••••••${v.slice(-4)}`);

const pad = (n: number) => String(n).padStart(2, "0");

/** "刚刚 · 成功" style, from the log's epoch ms */
export function lastLabel(last: LastSend | null): string {
  if (!last || !last.created_at) return "尚未推送";
  const at = new Date(last.created_at);
  const now = new Date();
  const sameDay = at.toDateString() === now.toDateString();
  const time = `${pad(at.getHours())}:${pad(at.getMinutes())}`;
  const when = sameDay
    ? `今天 ${time}`
    : at.getFullYear() === now.getFullYear()
      ? `${at.getMonth() + 1}月${at.getDate()}日 ${time}`
      : `${at.getFullYear()}-${pad(at.getMonth() + 1)}-${pad(at.getDate())} ${time}`;
  const status = last.status === "ok" ? "成功" : last.status === "failed" ? "失败" : (last.status ?? "");
  return `${when} · ${status}`;
}
