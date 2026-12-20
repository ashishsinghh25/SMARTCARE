import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, ArrowDown, ArrowUp, Check, Download, Mic, Minus, Phone, Send, Sparkles, Trash2 } from "lucide-react";
import { Card, Field, formatWhen, inputClass, plainButton, primaryButton, useAction } from "../../components/PartnerUI";
import { ActionMessage, SectionState, useApiResource } from "../../components/StatusViews";
import { apiDownload, apiFetch } from "../../services/api";

const LANGUAGES = [
  ["en", "English", "en-IN"],
  ["hi", "Hindi", "hi-IN"],
  ["kn", "Kannada", "kn-IN"],
  ["ta", "Tamil", "ta-IN"],
  ["te", "Telugu", "te-IN"],
  ["ml", "Malayalam", "ml-IN"],
  ["bn", "Bengali", "bn-IN"],
];
const EXAMPLES = ["I have had a fever since yesterday", "How do I prepare for a doctor's visit?", "What does HbA1c mean?", "My knee hurts when I walk"];
const fromAi = (source) => source === "gemini";
// Reading a photo or waiting for the AI service takes longer than a normal request.
const PATIENT_WAIT = 90000;

function Answer({ answer, go }) {
  const urgent = answer.emergency_escalation;
  return (
    <div className={`w-fit max-w-[90%] space-y-2.5 rounded-2xl rounded-bl-md border p-4 ${urgent ? "border-sc-danger bg-sc-danger/10" : "border-sc-border bg-sc-surface"}`}>
      {answer.points?.length > 0 ? (
        <>
          <p className="font-semibold">{answer.title}</p>
          <ul className="list-disc space-y-1.5 pl-5">
            {answer.points.map((p) => (
              <li key={p}>{p}</li>
            ))}
          </ul>
        </>
      ) : (
        <p className="whitespace-pre-line">{answer.reply}</p>
      )}
      {urgent ? (
        <a href={`tel:${answer.call_number}`} className="inline-flex items-center gap-2 rounded-full bg-sc-danger px-4 py-2 text-xs font-semibold text-white">
          <Phone className="h-4 w-4" /> Call {answer.call_number}
        </a>
      ) : (
        <button type="button" onClick={() => go("doctors", answer.suggested_department)} className="text-xs font-semibold text-sc-primary hover:underline">
          Find {answer.suggested_department} doctors
        </button>
      )}
      {!urgent && (
        <div className="space-y-1 border-t border-sc-border pt-2.5 text-xs text-sc-muted">
          <p className={fromAi(answer.source) ? "font-medium text-sc-warning" : ""}>{fromAi(answer.source) ? "Written by an AI model (Google Gemini). It can be wrong." : "From SMARTCARE's own health texts. No AI was used."}</p>
          {answer.language_note && <p>{answer.language_note}</p>}
          <p>{answer.disclaimer}</p>
        </div>
      )}
    </div>
  );
}

function Chat({ go, info }) {
  const [language, setLanguage] = useState("en");
  const [text, setText] = useState("");
  const [chat, setChat] = useState([]);
  const [listening, setListening] = useState(false);
  // The question and Gemini's words so far, while the answer is being written.
  const [writing, setWriting] = useState(null);
  const box = useRef(null);
  const ask = useAction();

  useEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [chat, writing]);

  const send = async (question) => {
    if (!question || ask.busy) return;
    setWriting({ question, text: "" });
    const body = JSON.stringify({ message: question, language });
    const answer = await ask.run(async () => {
      try {
        // The words appear as Google writes them; the last line is the whole answer and replaces them.
        const last = await apiFetch("/ai/chat/stream", {
          method: "POST",
          timeoutMs: PATIENT_WAIT,
          body,
          onLine: (line) => line.type === "text" && setWriting((w) => w && { ...w, text: w.text + line.text }),
        });
        if (last?.type !== "answer") throw new Error("The answer was cut off. Please ask again.");
        return last;
      } catch (err) {
        // A server without the step-by-step answer (for a few minutes during an update): ask the old way.
        if (err.status === 404) return apiFetch("/ai/chat", { method: "POST", timeoutMs: PATIENT_WAIT, body });
        throw err;
      }
    });
    setWriting(null);
    if (answer) {
      setChat((c) => [...c, { question, answer }]);
      setText("");
    }
  };
  const listen = () => {
    const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!Recognition) {
      ask.setMessage({ type: "error", text: "This browser has no voice input. Please type your question, or try Chrome or Edge." });
      return;
    }
    const rec = new Recognition();
    rec.lang = LANGUAGES.find(([id]) => id === language)[2];
    rec.onresult = (ev) => setText(ev.results[0][0].transcript);
    rec.onerror = () => ask.setMessage({ type: "error", text: "Voice input did not work. Check the microphone permission, or type your question." });
    rec.onend = () => setListening(false);
    setListening(true);
    rec.start();
  };

  return (
    <Card
      title="Ask a health question"
      action={
        <select aria-label="Language" value={language} onChange={(e) => setLanguage(e.target.value)} className="rounded-xl border border-sc-border bg-sc-elevated px-3 py-2 text-xs">
          {LANGUAGES.map(([id, label]) => (
            <option key={id} value={id}>
              {label}
            </option>
          ))}
        </select>
      }
    >
      <div ref={box} className="max-h-[32rem] min-h-[18rem] space-y-4 overflow-y-auto rounded-2xl bg-sc-elevated p-4 text-sm" aria-live="polite">
        {chat.length === 0 && !writing && (
          <div className="mx-auto flex max-w-lg flex-col items-center py-6 text-center">
            <span className="flex h-12 w-12 items-center justify-center rounded-full bg-sc-secondary/10 text-sc-secondary">
              <Sparkles className="h-6 w-6" />
            </span>
            <p className="mt-3 font-semibold">What would you like to know?</p>
            <p className="mt-1 text-xs text-sc-muted">General health information, what a lab value means, or which department fits. You never get a diagnosis or a prescription here.</p>
            <div className="mt-4 flex flex-wrap justify-center gap-2">
              {EXAMPLES.map((q) => (
                <button key={q} type="button" disabled={ask.busy} onClick={() => send(q)} className="rounded-full border border-sc-border bg-sc-surface px-3.5 py-2 text-xs font-medium hover:border-sc-primary disabled:opacity-60">
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}
        {chat.map(({ question, answer }, i) => (
          <div key={i} className="space-y-2.5">
            <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-sc-primary px-4 py-2.5 text-white">{question}</p>
            <Answer answer={answer} go={go} />
          </div>
        ))}
        {writing && (
          <div className="space-y-2.5">
            <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-md bg-sc-primary px-4 py-2.5 text-white">{writing.question}</p>
            {writing.text ? (
              <div className="w-fit max-w-[90%] space-y-2.5 rounded-2xl rounded-bl-md border border-sc-border bg-sc-surface p-4">
                <p className="whitespace-pre-line">{writing.text}</p>
                <p className="text-xs font-medium text-sc-warning">Google Gemini is writing...</p>
              </div>
            ) : (
              <p className="text-xs text-sc-muted">Looking for an answer... When Google is busy this can take up to a minute.</p>
            )}
          </div>
        )}
      </div>
      <div className="mt-3">
        <ActionMessage message={ask.message} onClose={() => ask.setMessage(null)} />
      </div>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send(text.trim());
        }}
        className="mt-3 flex gap-2"
      >
        <button type="button" onClick={listen} disabled={listening} aria-label="Speak your question" className={`flex h-11 w-11 shrink-0 items-center justify-center rounded-full border ${listening ? "border-sc-danger bg-sc-danger/10 text-sc-danger" : "border-sc-border hover:bg-sc-elevated"}`}>
          <Mic className="h-5 w-5" />
        </button>
        <input value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} aria-label="Your question" placeholder={listening ? "Listening..." : "Type your question"} className="h-11 min-w-0 flex-1 rounded-full border border-sc-border bg-sc-elevated px-4 text-sm outline-none focus:border-sc-primary" />
        <button type="submit" disabled={ask.busy || !text.trim()} aria-label="Send" className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-sc-primary text-white hover:bg-sc-primary-hover disabled:opacity-50">
          <Send className="h-5 w-5" />
        </button>
      </form>
      {info && <p className="mt-3 text-xs text-sc-muted">{info.privacy_note}</p>}
    </Card>
  );
}

const FLAGS = {
  HIGH: ["Above the range", ArrowUp, "bg-sc-danger/10 text-sc-danger"],
  LOW: ["Below the range", ArrowDown, "bg-sc-danger/10 text-sc-danger"],
  NORMAL: ["Within the range", Check, "bg-sc-success/10 text-sc-success"],
  NOT_COMPARED: ["Not compared", Minus, "bg-sc-elevated text-sc-muted"],
};
function Flag({ value }) {
  const [label, Icon, tone] = FLAGS[value] || FLAGS.NOT_COMPARED;
  return (
    <span className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full px-2.5 py-1 text-[11px] font-bold ${tone}`}>
      <Icon className="h-3.5 w-3.5" /> {label}
    </span>
  );
}

function Part({ number, title, note, children }) {
  return (
    <section className="border-t border-sc-border pt-4">
      <h3 className="flex items-center gap-2.5 text-sm font-bold">
        <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-sc-primary/10 text-xs text-sc-primary">{number}</span>
        {title}
      </h3>
      {note && <p className="mt-1 pl-[2.125rem] text-xs text-sc-muted">{note}</p>}
      <div className="mt-3">{children}</div>
    </section>
  );
}

/** One check in three clearly separated parts: what was read, the comparison, and the explanation. */
function CheckResult({ check, onDelete, action }) {
  const items = check.extracted_parameters || [];
  const outside = items.filter((p) => p.flagged_result === "HIGH" || p.flagged_result === "LOW");
  const within = items.filter((p) => p.flagged_result === "NORMAL");
  const open = items.filter((p) => p.flagged_result === "NOT_COMPARED");
  const disagrees = items.filter((p) => p.printed_flag && p.flagged_result !== p.printed_flag);
  const explained = items.filter((p) => p.explanation);
  const ai = fromAi(check.explanation_source);
  return (
    <Card
      title={check.title}
      action={
        <div className="flex gap-2">
          <button type="button" disabled={action.busy} onClick={() => action.run(() => apiDownload(`/ai/reports/${check.id}/download`, "report-check.pdf"))} className={`inline-flex items-center gap-1.5 ${plainButton}`}>
            <Download className="h-4 w-4" /> PDF
          </button>
          <button type="button" disabled={action.busy} aria-label="Delete this check" onClick={() => onDelete(check)} className={`${plainButton} text-sc-muted hover:text-sc-danger`}>
            <Trash2 className="h-4 w-4" />
          </button>
        </div>
      }
    >
      <div className="space-y-5">
        <p className="-mt-2 text-xs text-sc-muted">
          Laboratory: {check.laboratory || "not found in the text"}. Report date: {check.report_date || "not found in the text"}.
        </p>
        {check.reading_note && (
          <p className="flex gap-2 rounded-xl bg-sc-warning/10 p-3 text-xs text-sc-warning">
            <AlertTriangle className="h-4 w-4 shrink-0" /> {check.reading_note}
          </p>
        )}
        <Part number={1} title="What the report says" note="Read by a computer program. Nothing is added: what the report does not print is shown as missing.">
          {items.length === 0 ? (
            <p className="text-xs text-sc-muted">No laboratory values were recognised in this text.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-sc-muted">
                  <tr>
                    <th className="pb-2 pr-3 font-semibold">Test</th>
                    <th className="pb-2 pr-3 font-semibold">Result</th>
                    <th className="pb-2 font-semibold">Range in the report</th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((p) => (
                    <tr key={p.test_name} className="border-t border-sc-border align-top" title={p.source_line ? `Line in the report: ${p.source_line}` : undefined}>
                      <td className="py-2.5 pr-3 font-semibold">{p.test_name}</td>
                      <td className="py-2.5 pr-3 tabular-nums">
                        {p.extracted_value} {p.unit || <span className="text-sc-muted">(no unit)</span>}
                      </td>
                      <td className="py-2.5 tabular-nums">{p.reference_range || <span className="text-sc-muted">Not printed</span>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Part>
        {items.length > 0 && (
          <Part number={2} title="Compared with the report's own ranges" note="Only ranges printed in this report are used. Above or below is not a diagnosis.">
            <ul className="space-y-2 text-xs">
              {[...outside, ...within, ...open].map((p) => (
                <li key={p.test_name} className="flex items-center justify-between gap-3 rounded-xl bg-sc-elevated px-3.5 py-2.5">
                  <span className="min-w-0 font-semibold">{p.test_name}</span>
                  <Flag value={p.flagged_result} />
                </li>
              ))}
            </ul>
            {open.length > 0 && <p className="mt-2 text-xs text-sc-muted">Not compared means that the report gives no range for this test. Ask the laboratory or your doctor.</p>}
            {disagrees.length > 0 && <p className="mt-2 text-xs text-sc-warning">The laboratory marked {disagrees.map((p) => p.test_name).join(", ")} differently. Trust the report, and ask your doctor.</p>}
          </Part>
        )}
        <Part number={3} title="Explanation" note={ai ? "Written by an AI model (Google Gemini). It can contain mistakes." : "General texts from SMARTCARE about what the tests measure. No AI was used."}>
          <div className="space-y-3 text-sm">
            <p className="whitespace-pre-line">{check.ai_explanation}</p>
            {!ai && explained.length > 0 && (
              <dl className="space-y-2 text-xs">
                {explained.map((p) => (
                  <div key={p.test_name}>
                    <dt className="inline font-semibold">{p.test_name}: </dt>
                    <dd className="inline text-sc-muted">{p.explanation}</dd>
                  </div>
                ))}
              </dl>
            )}
            <p className="text-xs text-sc-muted">{check.disclaimer}</p>
          </div>
        </Part>
      </div>
    </Card>
  );
}

function ReportCheck({ records, recordId, info }) {
  const history = useApiResource("/ai/reports", { select: (r) => r.analyses || [] });
  const [picked, setSource] = useState(null); // null: not chosen yet, because the records may still be loading
  const source = picked ?? (records.some((r) => r.id === recordId) ? recordId : records.length ? "" : "text");
  const [text, setText] = useState("");
  const [file, setFile] = useState(null);
  const [useAi, setUseAi] = useState(false);
  const [openId, setOpenId] = useState(null);
  const check = useAction(history.reload);
  const result = useAction(history.reload);
  const rows = history.data || [];
  const shown = rows.find((r) => r.id === openId) || null;
  const ready = source === "text" ? text.trim() : source === "file" ? file : source;

  const run = async (e) => {
    e.preventDefault();
    let options;
    if (source === "file") {
      const body = new FormData();
      body.append("file", file);
      body.append("use_ai", useAi);
      options = { body };
    } else {
      options = { body: JSON.stringify({ ...(source === "text" ? { report_text: text } : { record_id: source }), use_ai: useAi }) };
    }
    const id = await check.run(async () => (await apiFetch("/ai/report/analyze", { method: "POST", timeoutMs: PATIENT_WAIT, ...options })).analysis.id);
    if (id) setOpenId(id);
  };
  const remove = async (item) => {
    if (!window.confirm(`Delete the check "${item.title}"? The report itself stays in your health records.`)) return;
    if (await result.run(() => apiFetch(`/ai/reports/${item.id}`, { method: "DELETE" }), "The check was deleted.")) setOpenId(null);
  };

  return (
    <div className="grid items-start gap-5 xl:grid-cols-5">
      <div className="space-y-5 xl:col-span-2">
        <Card title="Check a lab report">
          <form onSubmit={run} className="space-y-3">
            <p className="text-xs text-sc-muted">The values are read and compared with the ranges printed in the same report.</p>
            <ActionMessage message={check.message} onClose={() => check.setMessage(null)} />
            <Field label="Report">
              <select value={source} onChange={(e) => setSource(e.target.value)} className={inputClass}>
                {records.length > 0 && (
                  <>
                    <option value="">Choose from my records</option>
                    {records.map((r) => (
                      <option key={r.id} value={r.id}>
                        {[r.title, r.record_date].filter(Boolean).join(", ")}
                      </option>
                    ))}
                  </>
                )}
                <option value="file">Choose a file (it is not saved)</option>
                <option value="text">Paste the text</option>
              </select>
            </Field>
            {source === "text" && <textarea rows={7} value={text} onChange={(e) => setText(e.target.value)} aria-label="Report text" placeholder={"Hemoglobin 10.6 g/dL 12.0 - 16.0\nHbA1c 6.7 % 4.0 - 5.6"} className={`${inputClass} text-sm`} />}
            {source === "file" && <input type="file" aria-label="Report file" accept=".pdf,.png,.jpg,.jpeg,.txt" onChange={(e) => setFile(e.target.files?.[0] || null)} className="block w-full rounded-xl border border-dashed border-sc-border bg-sc-elevated p-3 text-xs file:mr-3 file:rounded-lg file:border-0 file:bg-sc-primary file:px-3 file:py-1.5 file:text-xs file:font-semibold file:text-white" />}
            {info?.gemini_configured && (
              <label className="flex gap-2.5 rounded-xl bg-sc-elevated p-3 text-xs">
                <input type="checkbox" checked={useAi} onChange={(e) => setUseAi(e.target.checked)} className="mt-0.5 h-4 w-4 shrink-0 accent-sc-primary" />
                <span>Let Google Gemini explain the values. Only test names, values and ranges are sent. Your name, the laboratory and the file are not. On the free Gemini plan Google may keep what is sent to improve its services.</span>
              </label>
            )}
            <button type="submit" disabled={check.busy || !ready} className={`w-full ${primaryButton}`}>
              {check.busy ? "Reading the report..." : "Check values"}
            </button>
          </form>
        </Card>
        <Card title={`Earlier checks (${rows.length})`}>
          <SectionState loading={history.loading && !history.data} error={history.error} onRetry={history.reload} isEmpty={rows.length === 0} emptyText="Your checks are kept here until you delete them.">
            <ul className="space-y-2 text-xs">
              {rows.slice(0, 20).map((r) => (
                <li key={r.id}>
                  <button type="button" aria-pressed={openId === r.id} onClick={() => setOpenId(r.id)} className={`w-full rounded-xl border p-3 text-left ${openId === r.id ? "border-sc-primary bg-sc-primary/5" : "border-transparent bg-sc-elevated hover:border-sc-border"}`}>
                    <span className="block truncate text-sm font-semibold">{r.title}</span>
                    <span className="text-sc-muted">
                      {formatWhen(r.created_at)}, {r.extracted_parameters?.length || 0} values, {r.comparison?.outside || 0} outside the range
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          </SectionState>
        </Card>
      </div>
      <div className="space-y-5 xl:col-span-3">
        <ActionMessage message={result.message} onClose={() => result.setMessage(null)} />
        {shown ? (
          <CheckResult check={shown} onDelete={remove} action={result} />
        ) : (
          <Card title="Result">
            <p className="py-10 text-center text-xs text-sc-muted">Choose a report and press Check values, or open an earlier check.</p>
          </Card>
        )}
      </div>
    </div>
  );
}

export function Assistant({ go, records, recordId }) {
  const [mode, setMode] = useState(recordId ? "report" : "chat");
  const info = useApiResource("/ai/info");
  return (
    <div className="space-y-5">
      <div role="group" aria-label="What do you need?" className="inline-flex rounded-full border border-sc-border bg-sc-surface p-1 text-xs font-semibold">
        {[
          ["chat", "Ask a question"],
          ["report", "Check a lab report"],
        ].map(([id, label]) => (
          <button key={id} type="button" aria-pressed={mode === id} onClick={() => setMode(id)} className={`rounded-full px-4 py-2 ${mode === id ? "bg-sc-primary text-white" : "text-sc-muted hover:text-sc-text"}`}>
            {label}
          </button>
        ))}
      </div>
      {mode === "chat" ? <Chat go={go} info={info.data} /> : <ReportCheck records={records} recordId={recordId} info={info.data} />}
    </div>
  );
}
