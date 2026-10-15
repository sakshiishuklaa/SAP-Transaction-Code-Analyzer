import { useEffect, useRef, useState } from "react";
import type { ChangeEvent, DragEvent, FormEvent, ReactNode } from "react";

const API_BASE = (import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

type ReportData = {
  title?: string;
  summary?: {
    character_count?: number;
    heading_count?: number;
    table_count?: number;
    field_count?: number;
  };
  headings?: Array<{ level: number; text: string }>;
  fields?: Array<{ label: string; value: string }>;
};
type Step = {
  step_number?: number;
  action?: string;
  field?: string;
  value?: string;
  response?: string;
  status?: string;
  error_message?: string;
  [key: string]: unknown;
};
type SearchResult = {
  id: string;
  text: string;
  score: number;
  metadata: Record<string, unknown>;
};
type AnalysisResult = {
  step_number: number;
  layman_explanation: string;
  expected_behavior: string;
  observed_behavior: string;
  potential_issue: string;
  possible_root_cause: string;
  suggested_solution: string;
  confidence: number;
  supporting_sources: Array<{
    source: string;
    excerpt: string;
    relevance_score: number;
  }>;
};
type StreamEvent = { event: string; data: string };

async function readResponse<T>(response: Response): Promise<T> {
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = (body as { detail?: unknown }).detail;
    throw new Error(typeof detail === "string" ? detail : `Request failed (${response.status})`);
  }
  return body as T;
}

async function postJson<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return readResponse<T>(response);
}

function parseSseBlock(block: string): StreamEvent | null {
  let event = "message";
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    if (line.startsWith(":")) continue;
    if (line.startsWith("event:")) event = line.slice(6).trim();
    if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
  }
  return data.length ? { event, data: data.join("\n") } : null;
}

function renderAnalysisText(text: string): ReactNode {
  return text.split(/(\*\*[\s\S]+?\*\*)/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    return part;
  });
}

async function consumeEventStream(
  response: Response,
  onEvent: (event: StreamEvent) => void,
): Promise<void> {
  if (!response.ok) {
    await readResponse(response);
    return;
  }
  if (!response.body) throw new Error("The browser could not read the response stream.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  while (true) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value, { stream: !done });
    const blocks = buffer.split(/\r?\n\r?\n/);
    buffer = blocks.pop() ?? "";
    for (const block of blocks) {
      const event = parseSseBlock(block);
      if (event) onEvent(event);
    }
    if (done) break;
  }
  const finalEvent = parseSseBlock(buffer);
  if (finalEvent) onEvent(finalEvent);
}

function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const common = {
    width: size,
    height: size,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.8,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true as const,
  };
  const paths: Record<string, ReactNode> = {
    upload: <><path d="M12 16V4" /><path d="m7 9 5-5 5 5" /><path d="M20 16.5v2A1.5 1.5 0 0 1 18.5 20h-13A1.5 1.5 0 0 1 4 18.5v-2" /></>,
    file: <><path d="M13 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V10Z" /><path d="M13 3v7h7M8 14h8M8 17h8" /></>,
    spark: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Z" /><path d="m19 15 .9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15Z" /></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8" /><path d="m16 16 4 4" /></>,
    check: <path d="m5 12 4 4L19 6" />,
    chevron: <path d="m9 18 6-6-6-6" />,
    close: <><path d="m18 6-12 12M6 6l12 12" /></>,
    pulse: <><path d="M3 12h4l3-8 4 16 3-8h4" /></>,
  };
  return <svg {...common}>{paths[name] ?? paths.spark}</svg>;
}

function App() {
  const [apiStatus, setApiStatus] = useState<"checking" | "online" | "offline">("checking");
  const [reportId, setReportId] = useState("");
  const [fileName, setFileName] = useState("");
  const [report, setReport] = useState<ReportData | null>(null);
  const [steps, setSteps] = useState<Step[]>([]);
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);
  const [query, setQuery] = useState("");
  const [analysisText, setAnalysisText] = useState("");
  const [analyses, setAnalyses] = useState<AnalysisResult[]>([]);
  const [phase, setPhase] = useState("");
  const [indexedCount, setIndexedCount] = useState<number | null>(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [dragging, setDragging] = useState(false);
  const fileInput = useRef<HTMLInputElement>(null);
  const hasReport = Boolean(reportId);

  useEffect(() => {
    const checkApi = async () => {
      try {
        await readResponse(await fetch(`${API_BASE}/ready`));
        setApiStatus("online");
      } catch {
        setApiStatus("offline");
      }
    };
    void checkApi();
  }, []);

  function resetMessages() {
    setError("");
    setPhase("");
  }

  async function upload(file: File) {
    resetMessages();
    setBusy("upload");
    setReport(null);
    setSteps([]);
    setSearchResults([]);
    setAnalyses([]);
    setAnalysisText("");
    setIndexedCount(null);
    setReportId("");
    setFileName(file.name);
    try {
      const form = new FormData();
      form.append("file", file);
      const result = await readResponse<{ report_id: string; filename: string }>(
        await fetch(`${API_BASE}/api/reports/upload`, { method: "POST", body: form }),
      );
      setReportId(result.report_id);
      setFileName(result.filename);
      setPhase("Report uploaded. Parse it to inspect the content and extract VA01 steps.");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Upload failed.");
      setFileName("");
    } finally {
      setBusy("");
    }
  }

  function onFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (file) void upload(file);
    event.target.value = "";
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file) void upload(file);
  }

  async function runAction<T>(key: string, action: () => Promise<T>, onSuccess: (result: T) => void) {
    resetMessages();
    setBusy(key);
    try {
      onSuccess(await action());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The request could not be completed.");
    } finally {
      setBusy("");
    }
  }

  function parseReport() {
    void runAction(
      "parse",
      () => postJson<{ report: ReportData }>(`/api/reports/${reportId}/parse`),
      (result) => {
        setReport(result.report);
        setPhase("Report parsed successfully.");
      },
    );
  }

  function extractSteps() {
    void runAction(
      "steps",
      () => postJson<{ steps: Step[] }>(`/api/reports/${reportId}/steps`),
      (result) => {
        setSteps(result.steps);
        setPhase(`${result.steps.length} execution ${result.steps.length === 1 ? "step" : "steps"} extracted.`);
      },
    );
  }

  function indexReport() {
    void runAction(
      "index",
      () => postJson<{ chunks_indexed: number }>(`/api/retrieval/ingest/${reportId}`),
      (result) => {
        setIndexedCount(result.chunks_indexed);
        setPhase(`Report indexed. ${result.chunks_indexed} evidence chunks are ready to search.`);
      },
    );
  }

  function searchEvidence(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!query.trim()) return;
    void runAction(
      "search",
      () => postJson<{ results: SearchResult[] }>("/api/retrieval/query", {
        query: query.trim(),
        report_id: reportId || undefined,
        top_k: 5,
      }),
      (result) => setSearchResults(result.results),
    );
  }

  async function streamAnalysis() {
    resetMessages();
    setAnalysisText("");
    setBusy("stream");
    try {
      const response = await fetch(`${API_BASE}/api/reports/${reportId}/analyze/stream`, { method: "POST" });
      await consumeEventStream(response, ({ event, data }) => {
        if (event === "token") setAnalysisText((current) => current + data);
        if (event === "status") {
          try {
            const status = JSON.parse(data) as { status?: string };
            setPhase(status.status?.replace(/_/g, " ") ?? "Working");
          } catch {
            setPhase("Working");
          }
        }
        if (event === "error") {
          try {
            const payload = JSON.parse(data) as { detail?: string };
            setError(payload.detail ?? "Analysis failed.");
          } catch {
            setError(data || "Analysis failed.");
          }
        }
        if (event === "done") setPhase("Live analysis complete.");
      });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Streaming analysis failed.");
    } finally {
      setBusy("");
    }
  }

  function structuredAnalysis() {
    void runAction(
      "structured",
      () => postJson<{ analyses: AnalysisResult[] }>(`/api/reports/${reportId}/analyze`),
      (result) => {
        setAnalyses(result.analyses);
        setPhase(`${result.analyses.length} step analyses ready.`);
      },
    );
  }

  function formatStep(step: Step, index: number) {
    return String(step.action ?? step.field ?? step.value ?? step.response ?? step.error_message ?? `Execution step ${step.step_number ?? index + 1}`);
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <a className="brand" href="#" aria-label="Tracewise home">
          <span className="brand-mark"><Icon name="pulse" size={20} /></span>
          <span>tracewise<span className="brand-dot">.</span></span>
        </a>
        <div className="workspace-label">WORKSPACE</div>
        <button className="nav-item active"><span className="nav-icon"><Icon name="file" /></span> Report analysis <span className="nav-arrow"><Icon name="chevron" size={15} /></span></button>
        <div className="side-bottom">
          <div className="side-help">
            <span className="help-orb"><Icon name="spark" size={17} /></span>
            <div><strong>Built for clarity</strong><p>Turn SAP execution logs into answers your team can use.</p></div>
          </div>
          <div className="profile">
            <div className="avatar">VA</div>
            <div><strong>VA01 workspace</strong><small>Report intelligence</small></div>
            <span className="profile-menu">···</span>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div className="breadcrumb">Workspace <span>/</span> <strong>Report analysis</strong></div>
          <div className={`connection ${apiStatus}`}><span className="connection-dot" /> API {apiStatus === "checking" ? "checking" : apiStatus}</div>
        </header>

        <div className="content">
          <section className="intro">
            <div className="eyebrow"><span className="eyebrow-line" /> SAP VA01 · INTELLIGENCE</div>
            <h1>Understand what happened.<br /><span>Know what to do next.</span></h1>
            <p>Upload an execution report to uncover the story behind every step—grounded in your report and SAP knowledge.</p>
            <div className="intro-meta"><span><span className="mini-check"><Icon name="check" size={11} /></span> Evidence-grounded insights</span><i /> <span>Private to your workspace</span></div>
          </section>

          <section className="workflow-grid">
            <article className="card upload-card">
              <div className="card-heading">
                <div className="step-badge">01</div>
                <div><h2>Start with a report</h2><p>Upload your SAP VA01 execution report</p></div>
                <span className="card-icon soft-blue"><Icon name="upload" /></span>
              </div>
              <div
                className={`dropzone ${dragging ? "dragging" : ""} ${hasReport ? "has-file" : ""}`}
                onDragOver={(event) => { event.preventDefault(); setDragging(true); }}
                onDragLeave={() => setDragging(false)}
                onDrop={onDrop}
              >
                <input ref={fileInput} type="file" accept=".html,.htm,text/html" onChange={onFileChange} hidden />
                <div className="upload-symbol"><Icon name={hasReport ? "check" : "upload"} size={22} /></div>
                {hasReport ? (
                  <>
                    <strong className="file-title">{fileName}</strong>
                    <span className="drop-copy">Report ready to explore</span>
                    <button className="text-button" onClick={() => fileInput.current?.click()}>Choose a different file</button>
                  </>
                ) : (
                  <>
                    <strong>Drop your report here</strong>
                    <span className="drop-copy">or <button className="inline-button" onClick={() => fileInput.current?.click()}>browse files</button></span>
                    <span className="file-hint">HTML report · up to 10 MB</span>
                  </>
                )}
              </div>
              <div className="upload-foot"><span>🔒</span> Your report stays in your configured backend storage.</div>
            </article>

            <article className="card explore-card">
              <div className="card-heading">
                <div className="step-badge">02</div>
                <div><h2>Explore the evidence</h2><p>Parse, extract, and search report content</p></div>
                <span className="card-icon soft-violet"><Icon name="search" /></span>
              </div>
              <div className="action-row">
                <button className="secondary-button" disabled={!hasReport || Boolean(busy)} onClick={parseReport}>
                  {busy === "parse" ? <span className="spinner" /> : <Icon name="file" size={16} />} Parse report
                </button>
                <button className="secondary-button" disabled={!hasReport || Boolean(busy)} onClick={extractSteps}>
                  {busy === "steps" ? <span className="spinner" /> : <Icon name="check" size={16} />} Extract steps
                </button>
              </div>
              <div className="index-row">
                <div><strong>{indexedCount === null ? "Make evidence searchable" : `${indexedCount} evidence chunks indexed`}</strong><span>Index this report for evidence retrieval</span></div>
                <button className="icon-button" aria-label="Index report" disabled={!hasReport || Boolean(busy)} onClick={indexReport}>
                  {busy === "index" ? <span className="spinner" /> : <Icon name={indexedCount === null ? "chevron" : "check"} size={17} />}
                </button>
              </div>
              <form className="search-box" onSubmit={searchEvidence}>
                <Icon name="search" size={17} />
                <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search evidence in this report…" aria-label="Search report evidence" />
                <button aria-label="Search" disabled={!query.trim() || Boolean(busy)}>{busy === "search" ? <span className="spinner" /> : <span>↵</span>}</button>
              </form>
              {!hasReport && <div className="locked-note">Upload a report to unlock these tools</div>}
            </article>
          </section>

          <section className="card analysis-card">
            <div className="analysis-head">
              <div className="analysis-title">
                <span className="analysis-orb"><Icon name="spark" size={20} /></span>
                <div><div className="analysis-kicker">AI-POWERED TROUBLESHOOTING</div><h2>Get your analysis</h2></div>
              </div>
              <div className="analysis-actions">
                <button className="secondary-button structured-button" disabled={!hasReport || Boolean(busy)} onClick={structuredAnalysis}>
                  {busy === "structured" ? <span className="spinner" /> : null} Full structured report
                </button>
                <button className="primary-button" disabled={!hasReport || Boolean(busy)} onClick={streamAnalysis}>
                  {busy === "stream" ? <><span className="button-pulse" /> Generating live…</> : <><Icon name="spark" size={16} /> Stream analysis</>}
                </button>
              </div>
            </div>
            {!hasReport && <div className="analysis-empty"><span className="empty-spark"><Icon name="spark" size={21} /></span><strong>Your next step starts with a report</strong><span>Upload an HTML report above to generate a live, evidence-grounded explanation.</span></div>}
            {hasReport && !analysisText && busy !== "stream" && !analyses.length && <div className="analysis-empty"><span className="empty-spark"><Icon name="spark" size={21} /></span><strong>Ready when you are</strong><span>Start a live analysis to watch the model explain the report as it works.</span></div>}
            {(analysisText || busy === "stream") && (
              <div className="stream-panel">
                <div className="stream-toolbar"><span className={`live-indicator ${busy === "stream" ? "is-live" : ""}`} /><strong>{busy === "stream" ? phase || "Preparing your report…" : "Live analysis"}</strong><span className="stream-label">STREAMING TEXT</span></div>
                <div className="stream-text">{analysisText ? renderAnalysisText(analysisText) : <span className="waiting-text">Retrieving report evidence before generation begins…</span>}{busy === "stream" && <span className="typing-cursor" />}</div>
              </div>
            )}
            {analyses.length > 0 && (
              <div className="structured-results">
                {analyses.map((item) => (
                  <article className="result-step" key={item.step_number}>
                    <div className="result-step-label">STEP {item.step_number} <span>{Math.round(item.confidence * 100)}% confidence</span></div>
                    <h3>{renderAnalysisText(item.layman_explanation)}</h3>
                    <div className="analysis-fields">
                      <div><strong>Observed</strong><p>{renderAnalysisText(item.observed_behavior)}</p></div>
                      <div><strong>Potential issue</strong><p>{renderAnalysisText(item.potential_issue)}</p></div>
                      <div><strong>Possible cause</strong><p>{renderAnalysisText(item.possible_root_cause)}</p></div>
                      <div><strong>Suggested solution</strong><p>{renderAnalysisText(item.suggested_solution)}</p></div>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </section>

          {(report || steps.length > 0 || searchResults.length > 0) && (
            <section className="results-grid">
              {report && (
                <article className="card result-card">
                  <div className="result-card-head"><div><span className="result-kicker">DOCUMENT OVERVIEW</span><h2>{report.title || fileName || "Parsed report"}</h2></div><span className="count-pill">{report.summary?.character_count ?? 0} chars</span></div>
                  <div className="summary-stats">
                    <div><strong>{report.summary?.heading_count ?? report.headings?.length ?? 0}</strong><span>Headings</span></div>
                    <div><strong>{report.summary?.table_count ?? 0}</strong><span>Tables</span></div>
                    <div><strong>{report.summary?.field_count ?? report.fields?.length ?? 0}</strong><span>Fields</span></div>
                  </div>
                  {!!report.headings?.length && <div className="heading-list">{report.headings.slice(0, 5).map((heading, index) => <div key={`${heading.text}-${index}`}><span>H{heading.level}</span>{heading.text}</div>)}</div>}
                </article>
              )}
              {steps.length > 0 && (
                <article className="card result-card">
                  <div className="result-card-head"><div><span className="result-kicker">EXECUTION TIMELINE</span><h2>Extracted steps</h2></div><span className="count-pill">{steps.length} steps</span></div>
                  <div className="step-list">{steps.slice(0, 8).map((step, index) => <div className="timeline-step" key={`${step.step_number ?? index}-${index}`}><span className="timeline-dot" /><div><span className="timeline-number">STEP {step.step_number ?? index + 1}</span><p>{formatStep(step, index)}</p></div></div>)}</div>
                  {steps.length > 8 && <span className="more-note">+ {steps.length - 8} more steps</span>}
                </article>
              )}
              {searchResults.length > 0 && (
                <article className="card result-card search-results-card">
                  <div className="result-card-head"><div><span className="result-kicker">RETRIEVED EVIDENCE</span><h2>Search results</h2></div><span className="count-pill">{searchResults.length} matches</span></div>
                  {searchResults.map((result, index) => <div className="evidence-item" key={result.id}><div className="evidence-meta"><span>0{index + 1}</span><span>{Math.round(result.score * 100)}% match</span></div><p>{result.text}</p></div>)}
                </article>
              )}
            </section>
          )}

          {phase && <div className="toast success-toast"><span className="toast-check"><Icon name="check" size={13} /></span>{phase}<button aria-label="Dismiss" onClick={() => setPhase("")}><Icon name="close" size={15} /></button></div>}
          {error && <div className="toast error-toast"><span className="error-mark">!</span>{error}<button aria-label="Dismiss" onClick={() => setError("")}><Icon name="close" size={15} /></button></div>}
          {apiStatus === "offline" && <div className="api-notice">Backend not reachable at {API_BASE}. Start the FastAPI server and refresh.</div>}

          <footer className="footer"><span>TRACEWISE <i /> SAP VA01 INTELLIGENCE</span><span>Grounded in your execution evidence</span></footer>
        </div>
      </main>
    </div>
  );
}

export default App;
