import { useEffect, useState } from "react";
import { apiGet, apiPost } from "../lib/api";
import s from "./ArenaBoard.module.css";

type ModelInfo = { enabled: boolean; base_url: string; models: string[]; lmring_url: string };
type Side = { label: string; model: string; text: string; ms: number };
type Battle = { prompt: string; sides: Side[] };
type Chat = { model: string; text: string; ms: number };
type LeaderRow = { model: string; games: number; wins: number; ties: number; losses: number; win_rate: number };
type Leaderboard = { leaderboard: LeaderRow[]; total: number };
type Winner = "x" | "y" | "tie";

const errText = (err: unknown) => (err instanceof Error ? err.message : "请求失败");
const sideOf = (battle: Battle, label: string) => battle.sides.find((side) => side.label === label);
const fmtMs = (ms: number) => (ms >= 1000 ? `${(ms / 1000).toFixed(1)}s` : `${Math.round(ms)}ms`);
// the contract does not pin the scale: accept both a 0–1 ratio and an already-scaled percentage
const winRate = (v: number) => `${(v <= 1 ? v * 100 : v).toFixed(1)}%`;
const verdict = (w: Winner) => (w === "tie" ? "平局" : w === "x" ? "X 更好" : "Y 更好");

/** 训练场: blind model battles, single-model trials and the win-rate table */
export function ArenaBoard() {
  const [tab, setTab] = useState<"battle" | "chat" | "leaderboard">("battle");
  const [info, setInfo] = useState<ModelInfo | null>(null);
  const [infoError, setInfoError] = useState("");

  const [prompt, setPrompt] = useState("");
  const [modelA, setModelA] = useState("");
  const [modelB, setModelB] = useState("");
  const [battle, setBattle] = useState<Battle | null>(null);
  const [battleBusy, setBattleBusy] = useState(false);
  const [battleError, setBattleError] = useState("");
  const [voted, setVoted] = useState<Winner | null>(null);
  const [voteBusy, setVoteBusy] = useState(false);
  const [voteError, setVoteError] = useState("");

  const [chatModel, setChatModel] = useState("");
  const [chatPrompt, setChatPrompt] = useState("");
  const [chat, setChat] = useState<Chat | null>(null);
  const [chatBusy, setChatBusy] = useState(false);
  const [chatError, setChatError] = useState("");

  const [board, setBoard] = useState<Leaderboard | null>(null);
  const [boardBusy, setBoardBusy] = useState(false);
  const [boardError, setBoardError] = useState("");

  useEffect(() => {
    let alive = true;
    apiGet<ModelInfo>("/api/arena/models")
      .then((r) => {
        if (!alive) return;
        setInfo(r);
        setModelA((v) => v || r.models[0] || "");
        setModelB((v) => v || r.models[1] || r.models[0] || "");
        setChatModel((v) => v || r.models[0] || "");
      })
      .catch((err: unknown) => {
        if (alive) setInfoError(errText(err));
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    if (tab !== "leaderboard") return;
    let alive = true;
    setBoardBusy(true);
    setBoardError("");
    apiGet<Leaderboard>("/api/arena/leaderboard")
      .then((r) => {
        if (alive) setBoard(r);
      })
      .catch((err: unknown) => {
        if (alive) setBoardError(errText(err));
      })
      .finally(() => {
        if (alive) setBoardBusy(false);
      });
    return () => {
      alive = false;
    };
  }, [tab]);

  const goSettings = () =>
    window.dispatchEvent(new CustomEvent("discovery-one-nav", { detail: { id: "settings" } }));

  const startBattle = async () => {
    if (!prompt.trim() || !modelA.trim() || !modelB.trim()) return;
    setBattleBusy(true);
    setBattleError("");
    setBattle(null);
    setVoted(null);
    setVoteError("");
    try {
      setBattle(
        await apiPost<Battle>("/api/arena/battle", {
          prompt,
          model_a: modelA.trim(),
          model_b: modelB.trim(),
        }),
      );
    } catch (err) {
      setBattleError(errText(err));
    } finally {
      setBattleBusy(false);
    }
  };

  const castVote = async (winner: Winner) => {
    if (!battle || voted || voteBusy) return;
    setVoteBusy(true);
    setVoteError("");
    try {
      await apiPost("/api/arena/vote", {
        prompt: battle.prompt,
        model_x: sideOf(battle, "模型 X")?.model ?? "",
        model_y: sideOf(battle, "模型 Y")?.model ?? "",
        winner,
      });
      setVoted(winner);
    } catch (err) {
      setVoteError(errText(err));
    } finally {
      setVoteBusy(false);
    }
  };

  const sendChat = async () => {
    if (!chatModel.trim() || !chatPrompt.trim()) return;
    setChatBusy(true);
    setChatError("");
    setChat(null);
    try {
      setChat(await apiPost<Chat>("/api/arena/chat", { model: chatModel.trim(), prompt: chatPrompt }));
    } catch (err) {
      setChatError(errText(err));
    } finally {
      setChatBusy(false);
    }
  };

  const disabled = info?.enabled === false;

  return (
    <div className={s.board}>
      <header className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>训练场</div>
          <div className={s.dateRow}>
            <h1 className={s.h1}>训练场</h1>
            <span className={s.headNote}>同一道题，两个模型盲测对比；投票后揭晓身份并计入胜率</span>
          </div>
        </div>
        {info?.lmring_url ? (
          <a className={s.link} href={info.lmring_url} target="_blank" rel="noreferrer">
            LMRing 完整对战平台 ↗
          </a>
        ) : null}
      </header>

      <div className={s.scroll}>
        {!info && !infoError && <p className={s.state}>正在读取模型配置…</p>}
        {infoError && <p className={s.error}>{infoError}</p>}
        {info && !info.enabled && (
          <div className={s.gate}>
            <p className={s.gateText}>
              后端还没有启用对战端点（当前地址：{info.base_url || "未配置"}）。先到「设置」里配置模型服务并保存到服务端，再回来开一局。
            </p>
            <button type="button" className={s.primary} onClick={goSettings}>
              去设置配置模型端点
            </button>
          </div>
        )}

        <datalist id="arena-models">
          {(info?.models ?? []).map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>

        <nav className={s.tabs} role="tablist" aria-label="对战试用分区">
          {([
            ["battle", "对战"],
            ["chat", "试用"],
            ["leaderboard", "排行榜"],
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

        {tab === "battle" && (
          <section className={s.section}>
            <div className={s.blockHead}>
              <i />
              对战
              <span className={s.hint}>投票前只显示「模型 X / Y」，不泄露真实模型名</span>
            </div>
            <div className={s.form}>
              <label className={s.field}>
                <span className={s.label}>提问</span>
                <textarea
                  className={s.textarea}
                  rows={4}
                  value={prompt}
                  placeholder="给两个模型同一道题…"
                  onChange={(e) => setPrompt(e.target.value)}
                />
              </label>
              <div className={s.modelRow}>
                <label className={s.field}>
                  <span className={s.label}>模型 A</span>
                  <input
                    className={s.input}
                    list="arena-models"
                    value={modelA}
                    placeholder="模型 id，可手填"
                    spellCheck={false}
                    onChange={(e) => setModelA(e.target.value)}
                  />
                </label>
                <label className={s.field}>
                  <span className={s.label}>模型 B</span>
                  <input
                    className={s.input}
                    list="arena-models"
                    value={modelB}
                    placeholder="模型 id，可手填"
                    spellCheck={false}
                    onChange={(e) => setModelB(e.target.value)}
                  />
                </label>
              </div>
              <div className={s.actions}>
                <button
                  type="button"
                  className={s.primary}
                  disabled={battleBusy || disabled || !prompt.trim() || !modelA.trim() || !modelB.trim()}
                  onClick={() => void startBattle()}
                >
                  {battleBusy ? "对战中…" : "开一局"}
                </button>
                {battleBusy && <span className={s.state}>两个模型正在回答…</span>}
                {battleError && <span className={s.error}>{battleError}</span>}
              </div>
            </div>

            {battle && (
              <>
                <div className={s.answerGrid}>
                  {(["模型 X", "模型 Y"] as const).map((label) => {
                    const side = sideOf(battle, label);
                    return (
                      <article key={label} className={s.answer}>
                        <header className={s.answerHead}>
                          <b>{label}</b>
                          <span>{side ? fmtMs(side.ms) : "—"}</span>
                        </header>
                        <div className={s.answerText}>{side?.text ?? "—"}</div>
                        {voted && <div className={s.reveal}>实际模型：{side?.model ?? "—"}</div>}
                      </article>
                    );
                  })}
                </div>
                <div className={s.votes}>
                  <span className={s.state}>{voted ? `已记录：${verdict(voted)}` : "哪一边的回答更好？"}</span>
                  <div className={s.voteRow}>
                    {(["x", "tie", "y"] as const).map((w) => (
                      <button
                        key={w}
                        type="button"
                        className={s.vote}
                        disabled={!!voted || voteBusy}
                        onClick={() => void castVote(w)}
                      >
                        {verdict(w)}
                      </button>
                    ))}
                  </div>
                  {voteError && <span className={s.error}>{voteError}</span>}
                </div>
              </>
            )}
          </section>
        )}

        {tab === "chat" && (
          <section className={s.section}>
            <div className={s.blockHead}>
              <i />
              试用
              <span className={s.hint}>单个模型直接问答</span>
            </div>
            <div className={s.form}>
              <label className={s.field}>
                <span className={s.label}>模型</span>
                <input
                  className={s.input}
                  list="arena-models"
                  value={chatModel}
                  placeholder="模型 id，可手填"
                  spellCheck={false}
                  onChange={(e) => setChatModel(e.target.value)}
                />
              </label>
              <label className={s.field}>
                <span className={s.label}>提问</span>
                <textarea
                  className={s.textarea}
                  rows={4}
                  value={chatPrompt}
                  placeholder="问点什么…"
                  onChange={(e) => setChatPrompt(e.target.value)}
                />
              </label>
              <div className={s.actions}>
                <button
                  type="button"
                  className={s.primary}
                  disabled={chatBusy || disabled || !chatModel.trim() || !chatPrompt.trim()}
                  onClick={() => void sendChat()}
                >
                  {chatBusy ? "发送中…" : "发送"}
                </button>
                {chatBusy && <span className={s.state}>模型正在回答…</span>}
                {chatError && <span className={s.error}>{chatError}</span>}
              </div>
            </div>
            {chat && (
              <article className={s.answer}>
                <header className={s.answerHead}>
                  <b>{chat.model}</b>
                  <span>{fmtMs(chat.ms)}</span>
                </header>
                <div className={s.answerText}>{chat.text}</div>
              </article>
            )}
          </section>
        )}

        {tab === "leaderboard" && (
          <section className={s.section}>
            <div className={s.blockHead}>
              <i />
              排行榜
              <span className={s.hint}>共 {board?.total ?? 0} 场有效对战</span>
            </div>
            {boardBusy && <p className={s.state}>加载中…</p>}
            {boardError && <p className={s.error}>{boardError}</p>}
            {board && (
              <div className={s.tableCard}>
                <div className={`${s.row} ${s.rowHead}`}>
                  <span>模型</span>
                  <span>场次</span>
                  <span>胜</span>
                  <span>平</span>
                  <span>负</span>
                  <span>胜率</span>
                </div>
                {board.leaderboard.map((r) => (
                  <div key={r.model} className={s.row}>
                    <span className={s.modelCell}>{r.model}</span>
                    <span>{r.games}</span>
                    <span>{r.wins}</span>
                    <span>{r.ties}</span>
                    <span>{r.losses}</span>
                    <span className={s.rate}>{winRate(r.win_rate)}</span>
                  </div>
                ))}
                {!board.leaderboard.length && <p className={s.empty}>还没有对战记录，先去「对战」开一局。</p>}
              </div>
            )}
          </section>
        )}
      </div>
    </div>
  );
}
