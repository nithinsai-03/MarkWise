"use client";

import {
  AlertCircle, ArrowDownToLine, ArrowUpRight, ArrowRight, BookOpen, Check, ChevronDown, ChevronLeft,
  ChevronRight, ChevronsUpDown, CircleHelp, Clipboard, FileScan, FileText, FlaskConical,
  History, Layers3, LoaderCircle, Maximize, Minus, Plus, ScanLine, ScanText, UploadCloud, X,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ChangeEvent, type DragEvent, type ReactNode } from "react";
import {
  API, LOCAL_SAMPLE, SAMPLE, formatFileSize, imageSource, request, statusLabel, uploadDate,
  type Detail, type Page, type Upload, type Uploads,
} from "./reader";

const emptyUploads: Uploads = { uploads: [], stats: { files: 0, pages: 0, attention: 0 } };
const batchLimit = 10;

function Brand() {
  return <div className="brand">
    <div className="brand-mark" aria-hidden="true"><ScanLine size={23} strokeWidth={2.3} /></div>
    <span>Mark<span className="brand-dot">Wise</span></span>
  </div>;
}

function Status({ status }: { status: Upload["status"] }) {
  return <span className={`status ${status}`}><i />{statusLabel[status]}</span>;
}

function Metric({ icon, label, value, color }: { icon: ReactNode; label: string; value: number; color: string }) {
  return <div className="metric">
    <span className={`metric-icon ${color}`}>{icon}</span>
    <div><p>{label}</p><strong>{value.toLocaleString("en-IN")}</strong></div>
  </div>;
}

function Dialog({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => { dialog.current?.showModal(); }, []);
  return <dialog ref={dialog} className="dialog" aria-labelledby="dialog-title"
    onCancel={event => { event.preventDefault(); close(); }}
    onClick={event => { if (event.target === event.currentTarget) close(); }}>
    <div className="dialog-shell">
      <div className="dialog-title"><h2 id="dialog-title">{title}</h2>
        <button className="icon-button" aria-label="Close dialog" onClick={close}><X size={19} /></button>
      </div>
      {children}
    </div>
  </dialog>;
}

type PendingFile = { file: File; message?: string; state: "waiting" | "uploading" | "uploaded" | "failed" };

function UploadDialog({ close, onUploaded }: { close: () => void; onUploaded: (upload: Upload) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<PendingFile[]>([]);
  const [busy, setBusy] = useState(false);
  const [hovering, setHovering] = useState(false);

  function add(incoming: FileList | null) {
    if (!incoming?.length || busy) return;
    setFiles(current => {
      const added = Array.from(incoming, file => {
        const allowed = /\.(pdf|jpe?g|png)$/i.test(file.name);
        const message = !allowed ? "Choose a PDF, JPEG, or PNG." :
          file.size === 0 ? "This file is empty." :
          file.size > 20 * 1024 * 1024 ? "This file exceeds 20 MB." : undefined;
        return { file, message, state: message ? "failed" as const : "waiting" as const };
      });
      return [...current, ...added].slice(0, batchLimit);
    });
  }

  function drop(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    setHovering(false);
    add(event.dataTransfer.files);
  }

  async function submit() {
    setBusy(true);
    let failures = 0;
    function patch(index: number, changes: Partial<PendingFile>) {
      setFiles(current => current.map((item, position) => position === index ? { ...item, ...changes } : item));
    }
    for (const [index, item] of files.entries()) {
      if (item.state !== "waiting") {
        if (item.state === "failed") failures += 1;
        continue;
      }
      patch(index, { state: "uploading" });
      const body = new FormData();
      body.append("file", item.file);
      try {
        onUploaded(await request<Upload>("/uploads", { method: "POST", body }));
        patch(index, { state: "uploaded" });
      } catch (error) {
        failures += 1;
        patch(index, { state: "failed", message: error instanceof Error ? error.message : "Upload failed." });
      }
    }
    setBusy(false);
    if (!failures) close();
  }

  const waiting = files.filter(item => item.state === "waiting").length;
  return <Dialog title="Upload answer sheets" close={() => { if (!busy) close(); }}>
    <p className="dialog-copy">Choose scanner PDFs or mobile photographs with English handwriting.</p>
    <button className={`dropzone ${hovering ? "dragging" : ""}`} disabled={busy || files.length >= batchLimit}
      onDragOver={event => { event.preventDefault(); setHovering(true); }} onDragLeave={() => setHovering(false)}
      onDrop={drop} onClick={() => input.current?.click()}>
      <span className="drop-icon"><UploadCloud size={24} /></span>
      <strong>Click to browse <span>or drag and drop</span></strong>
      <small>PDF, JPG, PNG · Up to 10 files · 20 MB per file</small>
    </button>
    <input ref={input} type="file" className="visually-hidden" tabIndex={-1} multiple
      accept=".pdf,.jpg,.jpeg,.png" onChange={(event: ChangeEvent<HTMLInputElement>) => {
        add(event.currentTarget.files);
        event.currentTarget.value = "";
      }} />
    {files.length > 0 && <ul className="chosen-files" aria-live="polite">
      {files.map((item, index) => <li key={`${item.file.name}-${index}`}>
        <FileText size={18} />
        <div><strong>{item.file.name}</strong><small className={item.message ? "error-text" : ""}>{item.message ?? formatFileSize(item.file.size)}</small></div>
        {item.state === "uploading" && <LoaderCircle className="spin" size={17} />}
        {item.state === "uploaded" && <Check className="success-text" size={18} />}
        {!busy && item.state !== "uploaded" && <button className="icon-button" aria-label={`Remove ${item.file.name}`}
          onClick={() => setFiles(current => current.filter((_, position) => position !== index))}><X size={15} /></button>}
      </li>)}
    </ul>}
    <div className="dialog-actions">
      <button className="button secondary" disabled={busy} onClick={close}>{waiting ? "Cancel" : "Close"}</button>
      <button className="button primary" disabled={busy || !waiting} onClick={submit}>
        {busy ? <LoaderCircle className="spin" size={17} /> : <UploadCloud size={17} />} {busy ? "Uploading…" : waiting ? `Upload ${waiting} ${waiting === 1 ? "file" : "files"}` : "Upload files"}
      </button>
    </div>
  </Dialog>;
}

function PageSelector({ number, total, change }: { number: number; total: number; change: (page: number) => void }) {
  return <div className="page-selector">
    <button className="icon-button" aria-label="Previous page" disabled={number <= 1} onClick={() => change(number - 1)}><ChevronLeft size={17} /></button>
    <label className="page-choice">
      <span>Page {number} of {total}</span><ChevronDown size={12} />
      <select aria-label="Select page" value={number} onChange={event => change(Number(event.target.value))}>
        {Array.from({ length: total }, (_, index) => <option key={index} value={index + 1}>Page {index + 1}</option>)}
      </select>
    </label>
    <button className="icon-button" aria-label="Next page" disabled={number >= total} onClick={() => change(number + 1)}><ChevronRight size={17} /></button>
  </div>;
}

function PageReview({ upload, page }: { upload: Detail; page: Page }) {
  const [enhanced, setEnhanced] = useState(false);
  const [zoom, setZoom] = useState(100);
  const [active, setActive] = useState<number | null>(null);
  const [copyState, setCopyState] = useState<"idle" | "done" | "failed">("idle");
  const preview = useRef<HTMLDivElement>(null);
  const activeBox = useRef<HTMLDivElement>(null);

  function selectRegion(index: number) {
    setActive(active === index ? null : index);
  }

  useEffect(() => {
    if (!activeBox.current || !preview.current) return;
    const box = activeBox.current.getBoundingClientRect();
    const panel = preview.current.getBoundingClientRect();
    if (box.top < panel.top + 15 || box.bottom > panel.bottom - 15) {
      preview.current.scrollBy({ top: box.top - panel.top - panel.height * 0.36, behavior: "smooth" });
    }
  }, [active]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(page.text);
      setCopyState("done");
    } catch {
      setCopyState("failed");
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([page.text], { type: "text/plain;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${upload.name.replace(/\.[^.]+$/, "")}-page-${page.number}.txt`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  return <div className="comparison">
    <section className="viewer-pane" aria-label="Source document">
      <div className="pane-header"><div className="pane-title"><FileScan size={17} /><h3>Source document</h3></div>
        <div className="segments" aria-label="Image variant">
          <button className={!enhanced ? "selected" : ""} aria-pressed={!enhanced} onClick={() => setEnhanced(false)}>Original</button>
          <button className={enhanced ? "selected" : ""} aria-pressed={enhanced} onClick={() => setEnhanced(true)}>Enhanced</button>
        </div>
      </div>
      <div className="scan-area" ref={preview}>
        <div className="sheet" style={{ width: `${zoom * 0.84}%`, maxWidth: `${zoom * 3.6}px`, aspectRatio: `${page.width} / ${page.height}` }}>
          {/* Native images preserve provider coordinates and allow switching evidence variants. */}
          <img src={imageSource(page, enhanced, upload.id === LOCAL_SAMPLE)}
            alt={`${enhanced ? "Enhanced" : "Original"} scan of page ${page.number}`} width={page.width} height={page.height} />
          {active !== null && page.regions[active] && <div className="region-box" ref={activeBox} aria-hidden="true" style={{
            left: `${100 * page.regions[active].bbox[0]}%`, top: `${100 * page.regions[active].bbox[1]}%`,
            width: `${100 * page.regions[active].bbox[2]}%`, height: `${100 * page.regions[active].bbox[3]}%`,
          }} />}
        </div>
      </div>
      <div className="pane-footer scan-footer">
        <span>{page.width.toLocaleString()} × {page.height.toLocaleString()} px</span>
        <div className="zoom-tools">
          <button className="icon-button" aria-label="Zoom out" disabled={zoom <= 70} onClick={() => setZoom(value => value - 15)}><Minus size={15} /></button>
          <span>{zoom}%</span>
          <button className="icon-button" aria-label="Zoom in" disabled={zoom >= 175} onClick={() => setZoom(value => value + 15)}><Plus size={15} /></button>
          <button className="icon-button fit" aria-label="Reset zoom" disabled={zoom === 100} onClick={() => setZoom(100)}><Maximize size={14} /></button>
        </div>
      </div>
    </section>
    <section className="transcript-pane" aria-label="Extracted handwriting">
      <div className="pane-header"><div className="pane-title"><ScanText size={17} /><h3>Recognized text</h3></div>
        <div className="text-actions">
          <button className="icon-button" title="Copy page text" aria-label="Copy page text" disabled={!page.text} onClick={copy}>
            {copyState === "done" ? <Check size={16} className="success-text" /> : <Clipboard size={16} />}
          </button>
          <button className="icon-button" title="Download text" aria-label="Download page text" disabled={!page.text} onClick={download}><ArrowDownToLine size={16} /></button>
        </div>
      </div>
      <div className="transcript">
        {page.flags.length > 0 && <div className="page-alert"><AlertCircle size={16} /><span>{page.flags.join(" · ")}</span></div>}
        {copyState === "failed" && <div className="page-alert" role="alert"><AlertCircle size={16} />Clipboard unavailable. Download the text instead.</div>}
        {copyState === "done" && <span className="visually-hidden" role="status">Text copied.</span>}
        {page.regions.length > 0 ? <div className="lines" aria-label="Select text to locate it on the scan">
          {page.regions.map((region, index) => <button key={index} type="button" aria-pressed={active === index}
            className={`text-line ${active === index ? "active" : ""}`} onClick={() => selectRegion(index)}>
            <span aria-hidden="true">{String(index + 1).padStart(2, "0")}</span><span>{region.text}</span>
          </button>)}
        </div> : <div className="empty-text"><ScanText size={28} /><p>No recognized text on this page.</p></div>}
      </div>
      <div className="pane-footer transcript-footer">
        <span>{page.provider ?? "Recognition unavailable"}</span>
        {page.confidence !== null && <span className="confidence" title="Mean raw provider confidence across detected regions. This score has not been calibrated.">
          <i />OCR signal {(page.confidence * 100).toFixed(0)}%
        </span>}
      </div>
    </section>
  </div>;
}

export default function Reader() {
  const [list, setList] = useState<Uploads>(emptyUploads);
  const [online, setOnline] = useState<boolean | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [detail, setDetail] = useState<Detail>(SAMPLE);
  const [pageNumber, setPageNumber] = useState(1);
  const [dialog, setDialog] = useState<"upload" | "help" | null>(null);
  const [notice, setNotice] = useState("");
  const [sampleBusy, setSampleBusy] = useState(false);
  const [retrying, setRetrying] = useState(false);
  const [filter, setFilter] = useState<"all" | "attention">("all");
  const [listOffset, setListOffset] = useState(0);
  const load = useRef(0);
  const selection = useRef<string | null>(null);

  const refresh = useCallback(async (uploadId: string | null, offset: number, activeFilter: "all" | "attention") => {
    const ticket = ++load.current;
    try {
      const [nextList, nextDetail] = await Promise.all([
        request<Uploads>(`/uploads?limit=12&offset=${offset}&attention=${activeFilter === "attention"}`),
        uploadId && uploadId !== LOCAL_SAMPLE ? request<Detail>(`/uploads/${uploadId}`) : Promise.resolve(null),
      ]);
      if (ticket !== load.current) return;
      setOnline(true);
      setList(nextList);
      if (nextDetail && selection.current === nextDetail.id) setDetail(nextDetail);
      if (!selection.current && nextList.uploads.length) {
        selection.current = nextList.uploads[0].id;
        setSelected(selection.current);
      }
    } catch {
      if (ticket === load.current) setOnline(false);
    }
  }, []);

  useEffect(() => {
    void refresh(selected, listOffset, filter);
    const timer = setInterval(() => void refresh(selected, listOffset, filter), 2300);
    return () => { clearInterval(timer); ++load.current; };
  }, [selected, listOffset, filter, refresh]);

  function choose(id: string) {
    selection.current = id;
    setSelected(id);
    setPageNumber(1);
    if (id === LOCAL_SAMPLE) setDetail(SAMPLE);
  }

  async function runSample() {
    setSampleBusy(true);
    setNotice("");
    try {
      const upload = await request<Upload>("/sample", { method: "POST" });
      setListOffset(0);
      setFilter("all");
      setDetail({ ...upload, pages: [] });
      choose(upload.id);
    } catch (error) {
      choose(LOCAL_SAMPLE);
      setNotice(`Live OCR is unavailable. The viewer shows a saved sample. ${error instanceof Error ? error.message : ""}`.trim());
    } finally {
      setSampleBusy(false);
    }
  }

  async function retry() {
    setRetrying(true);
    setNotice("");
    try {
      await request(`/uploads/${detail.id}/retry`, { method: "POST" });
      await refresh(detail.id, listOffset, filter);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Retry failed.");
    } finally {
      setRetrying(false);
    }
  }

  const display = selected && selected !== detail.id ?
    list.uploads.find(item => item.id === selected) : detail;
  const page = display?.id === detail.id ? detail.pages.find(item => item.number === pageNumber) : undefined;
  const filteredCount = filter === "attention" ? list.stats.attention : list.stats.files;
  const running = display?.status === "processing" || display?.status === "queued";
  const samplePreview = display?.id === LOCAL_SAMPLE;

  return <div className="app">
    <aside className="sidebar">
      <Brand />
      <nav aria-label="Workspace">
        <p className="nav-label">Workspace</p>
        <a className="nav-link current" href="#reader"><ScanText size={18} /><span>Answer sheet reader</span></a>
        <a className="nav-link" href="#uploads"><History size={18} /><span>Recent uploads</span></a>
      </nav>
      <div className="sidebar-bottom">
        <button className="nav-link" onClick={() => setDialog("help")}><BookOpen size={18} /><span>Reader guide</span></button>
        <div className="workspace-id">
          <div className="workspace-icon"><Layers3 size={17} /></div>
          <div><strong>MarkWise workspace</strong><small>CBSE Classes 6–8</small></div>
        </div>
      </div>
    </aside>
    <div className="main-column">
      <header className="topbar">
        <div className="breadcrumb"><Brand /><span>Workspace</span><ChevronRight size={14} /><strong>Answer sheet reader</strong></div>
        <div className="topbar-actions">
          <span className={`connection ${online === false ? "offline" : ""}`}><i />{online === false ? "Preview mode" : online ? "Local workspace" : "Connecting…"}</span>
          <button className="icon-button help" aria-label="Reader guide" title="Reader guide" onClick={() => setDialog("help")}><CircleHelp size={20} /></button>
        </div>
      </header>
      <main id="reader" className="content">
        <div className="intro">
          <div><h1>Answer sheet reader</h1><p>Turn scanned answer sheets into text you can review, page by page.</p></div>
          <div className="intro-actions">
            <button className="button secondary" onClick={runSample} disabled={sampleBusy}>
              {sampleBusy ? <LoaderCircle size={17} className="spin" /> : <FlaskConical size={17} />} Try sample
            </button>
            <button className="button primary" onClick={() => { setNotice(""); setDialog("upload"); }}><UploadCloud size={19} />Upload sheets</button>
          </div>
        </div>
        {notice && <div className="notice" role="status"><AlertCircle size={17} /><span>{notice}</span><button className="icon-button" aria-label="Dismiss message" onClick={() => setNotice("")}><X size={17} /></button></div>}
        <div className="metrics">
          <Metric icon={<FileText size={21} />} label="Files uploaded" value={list.stats.files} color="blue" />
          <Metric icon={<ScanLine size={21} />} label="Pages processed" value={list.stats.pages} color="teal" />
          <Metric icon={<AlertCircle size={21} />} label="Needs attention" value={list.stats.attention} color="amber" />
        </div>
        <section className="review" aria-label="Document viewer">
          <div className="review-header">
            <div className="file-heading">
              <div className="document-icon"><FileText size={22} /></div>
              <div>
                <div className="document-name"><h2>{display?.name ?? "Loading document…"}</h2>
                  {display?.sample && <span className="sample-label">Sample</span>}</div>
                <p className="document-details">
                  {display ? <>{display.page_count} {display.page_count === 1 ? "page" : "pages"} <b>·</b> {display.media_type === "application/pdf" ? "PDF document" : "Photograph"} <b>·</b> {display.sample ? "Synthetic practice sheet" : formatFileSize(display.bytes)}</> : "Retrieving page information"}
                </p>
              </div>
            </div>
            <div className="review-actions">
              {display && !samplePreview && <Status status={display.status} />}
              {display && <a className="icon-button original-download" aria-label="Download source file" title="Download source file"
                href={samplePreview ? "/sample/class-8-science.pdf" : `${API}/api/v1/uploads/${display.id}/original`} download><ArrowDownToLine size={17} /></a>}
              {display && <PageSelector number={pageNumber} total={display.page_count} change={setPageNumber} />}
            </div>
          </div>
          {running && <div className="progress-banner" aria-live="polite">
            <LoaderCircle className="spin" size={17} /><span>{display.status === "queued" ? "Waiting for the OCR worker" : `Processing pages · ${display.pages_processed} of ${display.page_count} complete`}</span>
            <progress value={display.pages_processed} max={display.page_count} aria-label="Pages processed" />
          </div>}
          {display && (display.status === "failed" || display.status === "needs_review") &&
            <div className="progress-banner warning" role="status">
              <AlertCircle size={17} /><span>{display.error ?? "Review flagged pages against the source before using the extracted text."}</span>
              <button className="button secondary compact" disabled={retrying} onClick={retry}>{retrying ? "Retrying…" : "Retry OCR"}</button>
            </div>}
          {page ? <PageReview key={`${display?.id}-${page.number}-${page.image_url}`} upload={detail} page={page} /> :
            <div className="viewer-empty" aria-live="polite">
              {running ? <LoaderCircle className="spin" size={30} /> : <FileScan size={30} />}
              <h3>{running ? "Preparing this page" : "Page preview unavailable"}</h3>
              <p>{running ? "The scan and text will appear here as soon as processing finishes." : "Choose another page or upload a readable scan."}</p>
            </div>}
        </section>
        <section id="uploads" className="history">
          <div className="section-header">
            <div><h2>Recent uploads</h2><p>Open an answer sheet to review its pages.</p></div>
            <div className="filter-control"><ChevronsUpDown size={15} /><select aria-label="Filter uploads" value={filter}
              onChange={event => { setFilter(event.target.value as "all" | "attention"); setListOffset(0); }}>
              <option value="all">All uploads</option><option value="attention">Needs attention</option>
            </select></div>
          </div>
          {list.uploads.length ? <ul className="upload-list">{list.uploads.map(item => <li key={item.id}>
            <button onClick={() => { choose(item.id); document.getElementById("reader")?.scrollIntoView({ behavior: "smooth" }); }}>
              <span className="history-file-icon"><FileText size={19} /></span>
              <span className="row-title"><strong>{item.name}</strong>
                <small>{item.page_count} {item.page_count === 1 ? "page" : "pages"} · {uploadDate(item.created_at)}{item.sample && " · Sample"}</small></span>
              <Status status={item.status} /><ArrowRight className="row-arrow" size={18} />
            </button>
          </li>)}</ul> : <div className="history-empty"><History size={24} />
            <strong>{filter === "attention" ? "No flagged uploads" : "No uploads yet"}</strong>
            <span>{filter === "attention" ? "Switch to all uploads to see every file." : "Upload a sheet or run the sample to start a new OCR job."}</span>
          </div>}
          {(listOffset > 0 || filteredCount > listOffset + 12) && <div className="history-pagination">
            <button className="button secondary compact" disabled={!listOffset} onClick={() => setListOffset(offset => offset - 12)}>Previous uploads</button>
            <button className="button secondary compact" disabled={filteredCount <= listOffset + 12} onClick={() => setListOffset(offset => offset + 12)}>More uploads</button>
          </div>}
        </section>
        <footer className="site-foot"><span>MarkWise · Handwritten answer-sheet reader</span><a href="#reader">Back to reader <ArrowUpRight size={14} /></a></footer>
      </main>
    </div>
    {dialog === "upload" && <UploadDialog close={() => setDialog(null)} onUploaded={upload => {
      setListOffset(0);
      setFilter("all");
      setDetail({ ...upload, pages: [] });
      choose(upload.id);
    }} />}
    {dialog === "help" && <Dialog title="Reader guide" close={() => setDialog(null)}>
      <p className="dialog-copy">The reader extracts English text from handwritten CBSE answer sheets and keeps the source beside it.</p>
      <ol className="guide-list"><li>Upload a scanner PDF or a JPEG or PNG photo. Each PDF can contain up to 30 pages.</li>
        <li>Choose a page and select a line of recognized text to see its source location.</li>
        <li>Compare original and enhanced images. Download the source file or the text for the current page.</li>
        <li>Review blank, low-resolution, or unreadable pages. Upload a clearer scan if the source is hard to read.</li>
      </ol>
      <div className="dialog-actions"><button className="button primary" onClick={() => setDialog(null)}>Done</button></div>
    </Dialog>}
  </div>;
}
