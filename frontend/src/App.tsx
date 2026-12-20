import { useEffect, useRef, useState } from "react";
import type { CSSProperties } from "react";
import {
  Activity, ArrowRight, Check, ChevronDown, Clapperboard, Clock3, CloudUpload,
  FileVideo2, Film, Globe2, Languages, Menu, ShieldCheck, Sparkles,
  Subtitles, Trash2, UploadCloud, X
} from "lucide-react";

type Language = "my" | "en";
type VideoInfo = { file: File; url: string; duration: number; width: number; height: number };
type JobInfo = { job_id: string; job_token: string; status: string; stage: string };
type SubtitleCue = { index: number; start: number; end: number; text: string; translated_text: string };
const API_BASE = import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000";

const copy = {
  my: {
    eyebrow: "AI SUBTITLE LOCALIZATION WORKSPACE",
    title: "နိုင်ငံခြားရုပ်ရှင်များကို\nမြန်မာစာတန်းထိုးပါ",
    subtitle: "မူရင်းအသံကို မပြောင်းလဲဘဲ နိုင်ငံခြားဘာသာစကားမှ သဘာဝကျသော မြန်မာစာတန်းထိုးအဖြစ် ပြောင်းလဲပါ။",
    newProject: "Project အသစ်",
    workflow: "လုပ်ဆောင်မှုအဆင့်များ",
    uploadTitle: "သင့်ဗီဒီယိုကို စတင်ထည့်သွင်းပါ",
    uploadSub: "ဗီဒီယိုဖိုင်ကို ဒီနေရာသို့ ဆွဲချပါ၊ သို့မဟုတ် ဖိုင်ရွေးချယ်ပါ။",
    browse: "ဗီဒီယိုဖိုင်ရွေးရန်",
    formats: "MP4, MKV, MOV, AVI, WebM",
    limit: "အများဆုံး ၂၀ မိနစ်",
    privacy: "ယာယီဖိုင်သာ အသုံးပြုမည်",
    privacySub: "V1 စနစ်တွင် ဗီဒီယိုမှတ်တမ်းကို အမြဲတမ်းသိမ်းဆည်းမည်မဟုတ်ပါ။",
    duration: "ကြာချိန်",
    resolution: "Resolution",
    size: "ဖိုင်အရွယ်အစား",
    ready: "ဖိုင်အဆင်သင့်ဖြစ်ပါပြီ",
    tooLong: "ဗီဒီယိုကြာချိန်သည် ၂၀ မိနစ်ထက် မကျော်ရပါ။",
    invalid: "ဤဗီဒီယိုဖိုင်အမျိုးအစားကို မပံ့ပိုးပါ။",
    next: "ဆက်လက်လုပ်ဆောင်ရန်",
    remove: "ဖိုင်ဖယ်ရှားရန်",
    stage1: "ဗီဒီယိုထည့်သွင်းခြင်း",
    stage2: "စာတန်းရှာဖွေခြင်း",
    stage3: "မြန်မာဘာသာပြန်ခြင်း",
    stage4: "ပြင်ဆင်ပြီး Export ထုတ်ခြင်း",
    noteTitle: "သတိပြုရန်",
    note: "ယခုအဆင့်တွင် Backend သို့ Upload လုပ်ပြီး Video ထဲရှိ စာတန်းများကို ရှာဖွေထုတ်ယူနိုင်ပါပြီ။ အသံမှ စာသားပြောင်းခြင်းနှင့် မြန်မာဘာသာပြန်ခြင်းအတွက် သီးခြား AI Model များ လိုအပ်နိုင်သည်။",
    footer: "သင့်ဗီဒီယိုသည် သင့်ပိုင်ဆိုင်မှုဖြစ်သည်။ သင်ခွင့်ပြုချက်ရှိသော အကြောင်းအရာများကိုသာ ပြုပြင်အသုံးပြုပါ။",
    language: "ဘာသာစကား"
  },
  en: {
    eyebrow: "AI SUBTITLE LOCALIZATION WORKSPACE",
    title: "Make every movie\nspeak Burmese.",
    subtitle: "Turn foreign-language dialogue into natural Burmese subtitles while keeping the original movie audio unchanged.",
    newProject: "New project",
    workflow: "Workflow",
    uploadTitle: "Start with your video",
    uploadSub: "Drag and drop a video here, or browse your device.",
    browse: "Choose video",
    formats: "MP4, MKV, MOV, AVI, WebM",
    limit: "Up to 20 minutes",
    privacy: "Temporary processing only",
    privacySub: "V1 is designed without permanent video history.",
    duration: "Duration",
    resolution: "Resolution",
    size: "File size",
    ready: "Your video is ready",
    tooLong: "Video duration must not exceed 20 minutes.",
    invalid: "This video format is not supported.",
    next: "Continue",
    remove: "Remove file",
    stage1: "Upload video",
    stage2: "Detect subtitles",
    stage3: "Translate to Burmese",
    stage4: "Edit & export",
    noteTitle: "Important",
    note: "Upload your video to the backend to extract embedded subtitles or try local speech recognition. Translation requires an installed Burmese language model.",
    footer: "Your video belongs to you. Only edit content you are authorized to modify.",
    language: "Language"
  }
};

const MAX_DURATION = 20 * 60;
const ACCEPTED = [".mp4", ".mkv", ".mov", ".avi", ".webm"];

function formatTime(seconds: number) {
  if (!Number.isFinite(seconds)) return "—";
  const s = Math.floor(seconds);
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`;
}
function formatSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function secondsToSrt(value: number): string {
  const ms = Math.max(0, Math.round(value * 1000));
  const h = Math.floor(ms / 3600000), m = Math.floor((ms % 3600000) / 60000);
  const sec = Math.floor((ms % 60000) / 1000), milli = ms % 1000;
  return `${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")},${String(milli).padStart(3, "0")}`;
}
function downloadText(filename: string, content: string, mime: string) {
  const blob = new Blob([content], { type: `${mime};charset=utf-8` });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a"); a.href = url; a.download = filename; a.click();
  URL.revokeObjectURL(url);
}

export default function App() {
  const [language, setLanguage] = useState<Language>("my");
  const [video, setVideo] = useState<VideoInfo | null>(null);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const [mobileMenu, setMobileMenu] = useState(false);
  const [busy, setBusy] = useState(false);
  const [jobStatus, setJobStatus] = useState("");
  const [job, setJob] = useState<JobInfo | null>(null);
  const [rendering, setRendering] = useState(false);
  const [renderProgress, setRenderProgress] = useState(0);
  const [renderStage, setRenderStage] = useState("");
  const [rendered, setRendered] = useState(false);
  const [previewTime, setPreviewTime] = useState(0);
  const [cues, setCues] = useState<SubtitleCue[]>([]);
  const [subtitleLanguage, setSubtitleLanguage] = useState<"my" | "en">("my");
  const [fontFamily, setFontFamily] = useState("Myanmar Text");
  const [fontSize, setFontSize] = useState(42);
  const [fontColor, setFontColor] = useState("#FFFFFF");
  const [outlineColor, setOutlineColor] = useState("#000000");
  const [backgroundOpacity, setBackgroundOpacity] = useState(35);
  const [subtitlePosition, setSubtitlePosition] = useState("bottom");
  const inputRef = useRef<HTMLInputElement>(null);
  const recoveryInputRef = useRef<HTMLInputElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [videoFrame, setVideoFrame] = useState({
  left: 0,
  top: 0,
  width: 0,
  height: 0
});
  const t = copy[language];

  useEffect(() => () => { if (video?.url) URL.revokeObjectURL(video.url); }, [video]);

  useEffect(() => {
  const element = videoRef.current;

  if (!element) return;

  const updateVideoFrame = () => {
    const container = element.parentElement;

    if (!container || !element.videoWidth || !element.videoHeight) return;

    const scale = Math.min(
      element.clientWidth / element.videoWidth,
      element.clientHeight / element.videoHeight
    );

    const width = element.videoWidth * scale;
    const height = element.videoHeight * scale;

    setVideoFrame({
      left: (element.clientWidth - width) / 2,
      top: (element.clientHeight - height) / 2,
      width,
      height
    });
  };

  element.addEventListener("loadedmetadata", updateVideoFrame);
  window.addEventListener("resize", updateVideoFrame);

  const observer = new ResizeObserver(updateVideoFrame);
  observer.observe(element);

  updateVideoFrame();

  return () => {
    element.removeEventListener("loadedmetadata", updateVideoFrame);
    window.removeEventListener("resize", updateVideoFrame);
    observer.disconnect();
  };
}, [video?.url]);

  const inspectFile = (file?: File) => {
    if (!file) return;
    setError("");
    const ext = `.${file.name.split(".").pop()?.toLowerCase()}`;
    if (!ACCEPTED.includes(ext)) { setError(t.invalid); return; }
    const url = URL.createObjectURL(file);
    const probe = document.createElement("video");
    probe.preload = "metadata";
    probe.onloadedmetadata = () => {
      const duration = probe.duration;
      if (!Number.isFinite(duration) || duration <= 0) {
        URL.revokeObjectURL(url); setError("Unable to read video metadata."); return;
      }
      if (duration > MAX_DURATION) {
        URL.revokeObjectURL(url); setError(t.tooLong); return;
      }
      setVideo({ file, url, duration, width: probe.videoWidth, height: probe.videoHeight });
    };
    probe.onerror = () => { URL.revokeObjectURL(url); setError("Unable to open this video. Please try another file."); };
    probe.src = url;
  };

  
const startAnalysis = async (existingCredentials?: JobInfo) => {
  if (!video || busy) return;

  setBusy(true);
  setError("");
  setCues([]);
  setJobStatus(
    existingCredentials
      ? "Resuming existing job..."
      : language === "my"
        ? "ဗီဒီယို Upload လုပ်နေသည်..."
        : "Uploading video..."
  );

  try {
    let credentials: JobInfo;

    if (existingCredentials) {
      // Reuse the recovered job. Do NOT upload the video again.
      credentials = existingCredentials;
    } else {
      const form = new FormData();
      form.append("file", video.file);

      const upload = await fetch(`${API_BASE}/api/jobs`, {
        method: "POST",
        body: form
      });

      const uploaded = await upload.json();
      if (!upload.ok) throw new Error(uploaded.detail || "Upload failed.");

      credentials = uploaded;
    }

    setJob(credentials);

    const started = await fetch(
      `${API_BASE}/api/jobs/${credentials.job_id}/analyze?source=auto`,
      {
        method: "POST",
        headers: { "X-Job-Token": credentials.job_token }
      }
    );

    const startData = await started.json();
    if (!started.ok) throw new Error(startData.detail || "Could not start analysis.");

    setJobStatus(
      language === "my"
        ? "စာတန်းများကို ရှာဖွေ/ဖတ်ရှုနေသည်..."
        : "Detecting and reading subtitles..."
    );

    for (let i = 0; i < 360; i++) {
      await new Promise(resolve => window.setTimeout(resolve, 2000));

      const statusRes = await fetch(
        `${API_BASE}/api/jobs/${credentials.job_id}`,
        { headers: { "X-Job-Token": credentials.job_token } }
      );

      const statusData = await statusRes.json();
      if (!statusRes.ok) throw new Error(statusData.detail || "Could not read job status.");

      if (statusData.status === "failed") {
        throw new Error(statusData.error || "Subtitle analysis failed.");
      }

      if (statusData.status === "analyzed") {
        const resultRes = await fetch(
          `${API_BASE}/api/jobs/${credentials.job_id}/subtitles`,
          { headers: { "X-Job-Token": credentials.job_token } }
        );

        const result = await resultRes.json();
        if (!resultRes.ok) throw new Error(result.detail || "Could not load subtitles.");

        setCues(result.cues || []);

        setJobStatus(
          result.translation_status === "completed"
            ? language === "my"
              ? "စာတန်းများ ရရှိပြီး ဘာသာပြန်ပြီးပါပြီ။"
              : "Subtitles extracted and translated."
            : result.translation_note ||
              (language === "my"
                ? "စာတန်းများ ရရှိပါပြီ။ ဘာသာပြန် Model မတပ်ဆင်ရသေးပါ။"
                : "Subtitles extracted. Translation model is not installed.")
        );

        return;
      }

      setJobStatus(`${statusData.stage || statusData.status}...`);
    }

    throw new Error("Analysis is taking too long. Check the backend status and try again.");
  } catch (e) {
    setError(e instanceof Error ? e.message : "Unexpected processing error.");
    setJobStatus("");
  } finally {
    setBusy(false);
  }
};

  
const resumeRecoveredJob = async (file?: File) => {
  if (!file || !video || busy) return;

  try {
    setError("");

    if (video.file.name.toLowerCase() !== "m6.mp4") {
      throw new Error("Please select the original m6.mp4 video first.");
    }

    const data = JSON.parse(await file.text());

    if (
      data.job_id !== "026780250f304efdbbce28681a28cc45" ||
      typeof data.job_token !== "string" ||
      data.job_token.length < 20
    ) {
      throw new Error("Invalid recovery credentials file.");
    }

    const credentials: JobInfo = {
      job_id: data.job_id,
      job_token: data.job_token,
      status: data.status || "queued",
      stage: data.stage || "uploaded"
    };

    await startAnalysis(credentials);
  } catch (e) {
    setError(e instanceof Error ? e.message : "Could not recover the existing job.");
  } finally {
    if (recoveryInputRef.current) {
      recoveryInputRef.current.value = "";
    }
  }
};


  const cancelJob = async () => {
  if (!job) return;

  try {
    const response = await fetch(
      `${API_BASE}/api/jobs/${job.job_id}`,
      {
        method: "DELETE",
        headers: {
          "X-Job-Token": job.job_token
        }
      }
    );

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || "Could not cancel the job.");
    }

    setJob(null);
    setBusy(false);
    setCues([]);
    setError("");
    setJobStatus(
      language === "my"
        ? "လုပ်ဆောင်မှုကို ပယ်ဖျက်လိုက်ပါပြီ။"
        : "Job cancelled successfully."
    );

  } catch (e) {
    setError(
      e instanceof Error ? e.message : "Could not cancel the job."
    );
  }
}; 

  const startRender = async () => {
    if (!job || !cues.length || rendering) return;
    setRendering(true); setRendered(false); setRenderProgress(0); setError("");
    setRenderStage(language === "my" ? "MP4 ဖန်တီးရန် ပြင်ဆင်နေသည်..." : "Preparing MP4 export...");
    try {

      console.log("RENDER STYLE SETTINGS:", {
  fontFamily,
  fontSize,
  fontColor,
  outlineColor,
  backgroundOpacity,
  position: subtitlePosition
});

      const response = await fetch(`${API_BASE}/api/jobs/${job.job_id}/render`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Job-Token": job.job_token },
        body: JSON.stringify({
          cues, subtitle_language: subtitleLanguage, font_family: fontFamily,
          font_size: fontSize, font_color: fontColor, outline_color: outlineColor,
          background_opacity: backgroundOpacity, position: subtitlePosition
        })
      });
      const started = await response.json();
      if (!response.ok) throw new Error(started.detail || "Could not start video rendering.");
      for (let i = 0; i < 2400; i++) {
        await new Promise(resolve => window.setTimeout(resolve, 1500));
        const statusResponse = await fetch(`${API_BASE}/api/jobs/${job.job_id}`, { headers: { "X-Job-Token": job.job_token } });
        const status = await statusResponse.json();
        if (!statusResponse.ok) throw new Error(status.detail || "Could not read rendering status.");
        setRenderProgress(Number(status.progress || 0));
        setRenderStage(status.progress_stage || status.stage || "Rendering...");
        if (status.status === "completed") {
          setRenderProgress(100); setRendered(true);
          setRenderStage(language === "my" ? "MP4 Export ပြီးပါပြီ။" : "MP4 export completed.");
          return;
        }
        if (status.status === "failed") throw new Error(status.error || "Video rendering failed.");
        if (status.status === "cancelled") throw new Error("Rendering was cancelled.");
        if (status.stage === "render_cancelled") {
          setRenderStage(language === "my" ? "Render လုပ်ခြင်းကို ရပ်ဆိုင်းလိုက်ပါပြီ။" : "Rendering cancelled.");
          return;
        }
      }
      throw new Error("Rendering is taking too long. Check the backend and try again.");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unexpected rendering error.");
    } finally { setRendering(false); }
  };

  const cancelRender = async () => {
    if (!job) return;
    try {
      const response = await fetch(`${API_BASE}/api/jobs/${job.job_id}/render/cancel`, { method: "POST", headers: { "X-Job-Token": job.job_token } });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || "Could not cancel rendering.");
      setRenderStage(language === "my" ? "Render လုပ်ခြင်းကို ရပ်ဆိုင်းလိုက်ပါပြီ။" : "Rendering cancelled.");
    } catch (e) { setError(e instanceof Error ? e.message : "Could not cancel rendering."); }
  };

  const downloadRenderedVideo = async () => {
    if (!job) return;
    try {
      const response = await fetch(`${API_BASE}/api/jobs/${job.job_id}/download`, { headers: { "X-Job-Token": job.job_token } });
      if (!response.ok) {
        const data = await response.json();
        throw new Error(data.detail || "Could not download the rendered video.");
      }
      const blob = await response.blob();
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = "myanmar-subtitled-video.mp4";
      document.body.appendChild(anchor); anchor.click(); anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 30000);
    } catch (e) { setError(e instanceof Error ? e.message : "Download failed."); }
  };

  const updateCue = (index: number, field: keyof SubtitleCue, value: string | number) => {
    setCues(current => current.map((cue, i) => i === index ? { ...cue, [field]: value } : cue));
  };

  const exportSrt = (which: "my" | "en") => {
    const content = cues.map((cue, i) => `${i + 1}\n${secondsToSrt(cue.start)} --> ${secondsToSrt(cue.end)}\n${which === "my" ? (cue.translated_text || cue.text) : cue.text}`).join("\n\n");
    downloadText(`myanmar-subtitles-${which}.srt`, content + "\n", "text/plain");
  };
  const exportVtt = (which: "my" | "en") => {
    const stamp = (n: number) => secondsToSrt(n).replace(",", ".");
    const content = "WEBVTT\n\n" + cues.map(cue => `${stamp(cue.start)} --> ${stamp(cue.end)}\n${which === "my" ? (cue.translated_text || cue.text) : cue.text}`).join("\n\n");
    downloadText(`myanmar-subtitles-${which}.vtt`, content + "\n", "text/vtt");
  };
  const exportAss = () => {
    const assTime = (n: number) => { const cs = Math.max(0, Math.round(n * 100)); return `${Math.floor(cs / 360000)}:${String(Math.floor((cs % 360000) / 6000)).padStart(2,"0")}:${String(Math.floor((cs % 6000) / 100)).padStart(2,"0")}.${String(cs % 100).padStart(2,"0")}`; };
    const assColor = (hex: string) => { const h = hex.replace("#", ""); const r=h.slice(0,2), g=h.slice(2,4), b=h.slice(4,6); return `&H00${b}${g}${r}`; };
    const alignment = subtitlePosition === "top" ? 8 : subtitlePosition === "middle" ? 5 : 2;
    const content = `[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\nScaledBorderAndShadow: yes\n\n[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\nStyle: Default,${fontFamily},${fontSize},${assColor(fontColor)},${assColor(fontColor)},${assColor(outlineColor)},&H${Math.round((100-backgroundOpacity)*2.55).toString(16).padStart(2,"0")}000000,0,0,0,0,100,100,0,0,1,2,0,${alignment},35,35,35,1\n\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n` + cues.map(cue => `Dialogue: 0,${assTime(cue.start)},${assTime(cue.end)},Default,,0,0,0,,${(cue.translated_text || cue.text).replace(/\n/g,"\\N")}`).join("\n");
    downloadText("myanmar-subtitles-styled.ass", content + "\n", "text/plain");
  };

  const removeVideo = () => {
    if (video) URL.revokeObjectURL(video.url);
    setVideo(null); setError(""); setCues([]); setJobStatus(""); setJob(null); setRendered(false); setRendering(false); setRenderProgress(0);
    if (inputRef.current) inputRef.current.value = "";
  };

  const editorInput: CSSProperties = { display: "block", width: "100%", boxSizing: "border-box", marginTop: 5, padding: "9px 10px", borderRadius: 8, border: "1px solid #40516b", background: "#101c30", color: "#f4f7fb", font: "inherit" };
  const editorButton: CSSProperties = { padding: "9px 12px", borderRadius: 9, border: "1px solid #536987", background: "#1b2b43", color: "#eaf2ff", cursor: "pointer", fontSize: 12, fontWeight: 600 };

  return (
    <div className="app-shell">
      <header className="topbar">
        <a className="brand" href="#" aria-label="Myanmar Movie Subtitle Studio home">
          <span className="brand-mark"><Clapperboard size={21} /></span>
          <span className="brand-copy"><strong>MYANMAR</strong><small>MOVIE SUBTITLE STUDIO</small></span>
        </a>
        <nav className={`nav-links ${mobileMenu ? "open" : ""}`}>
          <a className="nav-active" href="#workspace">{t.newProject}</a>
          <a href="#workflow">{t.workflow}</a>
          <a href="#privacy">Privacy</a>
        </nav>
        <div className="top-actions">
          <div className="language-switch">
            <Globe2 size={15} />
            <select aria-label={t.language} value={language} onChange={e => setLanguage(e.target.value as Language)}>
              <option value="my">မြန်မာ</option><option value="en">English</option>
            </select>
            <ChevronDown size={13} />
          </div>
          <button className="mobile-menu" onClick={() => setMobileMenu(v => !v)} aria-label="Toggle menu">
            {mobileMenu ? <X size={20} /> : <Menu size={20} />}
          </button>
        </div>
      </header>

      <main>
        <section className="hero">
          <div className="hero-copy">
            <div className="eyebrow"><span className="pulse-dot" />{t.eyebrow}</div>
            <h1>{t.title.split("\n").map((line, i) => <span key={line}>{line}{i === 0 && <br />}</span>)}</h1>
            <p>{t.subtitle}</p>
            <div className="hero-points">
              <span><ShieldCheck size={16} /> Original audio preserved</span>
              <span><Sparkles size={16} /> Natural Burmese subtitles</span>
            </div>
          </div>
          <div className="hero-art" aria-hidden="true">
            <div className="orbit orbit-one" /><div className="orbit orbit-two" />
            <div className="art-glow" />
            <div className="movie-card">
              <div className="movie-screen"><Film size={52} strokeWidth={1.1} /><div className="screen-lines"><i /><i /><i /></div></div>
              <div className="movie-caption"><span>ORIGINAL AUDIO</span><span className="audio-wave"><i/><i/><i/><i/><i/><i/><i/><i/><i/><i/><i/><i/></span></div>
              <div className="subtitle-chip"><span>မြန်မာစာတန်းထိုး</span><Languages size={16}/></div>
            </div>
            <div className="floating-tag tag-ai"><Sparkles size={14}/> AI TRANSLATION</div>
            <div className="floating-tag tag-srt"><Subtitles size={15}/> .SRT / .ASS</div>
          </div>
        </section>

        <section className="workspace-section" id="workspace">
          <div className="section-heading">
            <div><div className="section-kicker">01 / NEW PROJECT</div><h2>{t.uploadTitle}</h2><p>{t.uploadSub}</p></div>
            <div className="step-count"><span>STEP</span><strong>01</strong><i>/ 04</i></div>
          </div>

          <div className="workspace-grid">
            <div className="upload-panel">
            <input
  ref={recoveryInputRef}
  type="file"
  accept=".json,application/json"
  hidden
  onChange={e => resumeRecoveredJob(e.target.files?.[0])}
/>  
              {!video ? (
                <div
                  className={`dropzone ${dragging ? "dragging" : ""}`}
                  onDragOver={e => { e.preventDefault(); setDragging(true); }}
                  onDragLeave={() => setDragging(false)}
                  onDrop={e => { e.preventDefault(); setDragging(false); inspectFile(e.dataTransfer.files[0]); }}
                >
                  <input ref={inputRef} type="file" accept={ACCEPTED.join(",")} hidden onChange={e => inspectFile(e.target.files?.[0])} />
                  <div className="upload-icon"><UploadCloud size={30}/><span><Sparkles size={13}/></span></div>
                  <h3>{language === "my" ? "ဗီဒီယိုဖိုင်ကို ဒီနေရာသို့ ဆွဲချပါ" : "Drop your video file here"}</h3>
                  <p>{language === "my" ? "သို့မဟုတ် အောက်ပါခလုတ်မှ ဖိုင်ရွေးချယ်ပါ" : "or select a file from your device"}</p>
                  <button className="primary-button" onClick={() => inputRef.current?.click()}><CloudUpload size={17}/>{t.browse}<ArrowRight size={16}/></button>
                  
                  <div className="upload-meta"><span><FileVideo2 size={14}/>{t.formats}</span><span><Clock3 size={14}/>{t.limit}</span></div>
                </div>
              ) : (
                <div className="file-ready">
                  <div className="video-preview">
                    <video ref={videoRef}src={video.url}controls onTimeUpdate={e => setPreviewTime(e.currentTarget.currentTime)}/>
                    {(() => { const active = cues.find(cue => previewTime >= cue.start && previewTime <= cue.end)
                      
                    {(() => {
  const active = cues.find(
    cue => previewTime >= cue.start && previewTime <= cue.end
  );

  const previewText = active
    ? (subtitleLanguage === "my"
        ? (active.translated_text || active.text)
        : active.text)
    : "";

  if (!previewText || !video || !videoFrame.height) return null;

  const previewContainerHeight =
  videoRef.current?.clientHeight ?? 220;

  const frameBottom =
  previewContainerHeight - videoFrame.top - videoFrame.height;

  const verticalStyle =
    subtitlePosition === "bottom"
      ? {
          bottom: frameBottom + videoFrame.height * 0.055
        }
      : subtitlePosition === "top"
        ? {
            top: videoFrame.top + videoFrame.height * 0.055
          }
        : {
            top: videoFrame.top + videoFrame.height / 2,
            transform: "translateY(-50%)"
          };

  return (
    <div
      style={{
        position: "absolute",
        left: videoFrame.left + videoFrame.width * 0.05,
        width: videoFrame.width * 0.9,
        ...verticalStyle,
        textAlign: "center",
        color: fontColor,
        fontFamily,
        fontSize: `clamp(12px, ${fontSize / 3}px, 28px)`,
        whiteSpace: "normal",
        overflowWrap: "anywhere",
        boxSizing: "border-box",
        fontWeight: 700,
        lineHeight: 1.35,
        textShadow: `-2px -2px 0 ${outlineColor}, 2px -2px 0 ${outlineColor}, -2px 2px 0 ${outlineColor}, 2px 2px 0 ${outlineColor}`,
        background: `rgba(0,0,0,${backgroundOpacity / 100})`,
        borderRadius: 5,
        padding: "4px 8px",
        pointerEvents: "none",
        zIndex: 2
      }}
    >
      {previewText}
    </div>
  );
})()}
                      
                      ; const previewText = active ? (subtitleLanguage === "my" ? (active.translated_text || active.text) : active.text) : ""; return previewText ? <div style={{ position: "absolute", left: "5%", right: "5%", bottom: subtitlePosition === "bottom" ? 34 : subtitlePosition === "middle" ? "45%" : "auto", top: subtitlePosition === "top" ? 24 : "auto", transform: subtitlePosition === "middle" ? "translateY(50%)" : undefined, textAlign: "center", color: fontColor, fontFamily, fontSize: `clamp(12px, ${fontSize / 3}px, 28px)`, fontWeight: 700, lineHeight: 1.35, textShadow: `-2px -2px 0 ${outlineColor}, 2px -2px 0 ${outlineColor}, -2px 2px 0 ${outlineColor}, 2px 2px 0 ${outlineColor}`, background: `rgba(0,0,0,${backgroundOpacity / 100})`, borderRadius: 5, padding: "4px 8px", pointerEvents: "none", zIndex: 2 }}>{previewText}</div> : null; })()}
                    <span className="preview-label"><Check size={13}/> LOCAL PREVIEW</span>
                  </div>
                  <div className="file-details">
                    <div className="file-icon"><FileVideo2 size={22}/></div>
                    <div className="file-name"><strong title={video.file.name}>{video.file.name}</strong><small>{t.ready}</small></div>
                    <button className="icon-button danger" onClick={removeVideo} title={t.remove} aria-label={t.remove}><Trash2 size={17}/></button>
                  </div>
                  <div className="metadata-grid">
                    <div><span>{t.duration}</span><strong>{formatTime(video.duration)}</strong></div>
                    <div><span>{t.resolution}</span><strong>{video.width} × {video.height}</strong></div>
                    <div><span>{t.size}</span><strong>{formatSize(video.file.size)}</strong></div>
                  </div>
                  <button
  type="button"
  className="primary-button"
  style={{ marginBottom: 10, background: "#263b58" }}
  onClick={() => recoveryInputRef.current?.click()}
  disabled={busy}
>
  <ArrowRight size={17} />
  {language === "my" ? "ရှိပြီးသား Job ကို ပြန်စရန်" : "Resume Recovered Job"}
</button>
<button className="primary-button continue-button" onClick={() => startAnalysis()} disabled={busy}>{busy ? <Activity size={17} className="spin"/> : <ArrowRight size={17}/>}{busy ? (language === "my" ? "လုပ်ဆောင်နေသည်..." : "Processing...") : (language === "my" ? "Upload & စာတန်းရှာရန်" : "Upload & Analyze")}</button>

                  {job && busy && (
  <button
    type="button"
    onClick={cancelJob}
    style={{
      ...editorButton,
      width: "100%",
      marginTop: 10,
      borderColor: "#a45b69",
      color: "#ffb0bd"
    }}
  >
    {language === "my" ? "လုပ်ဆောင်မှု ပယ်ဖျက်ရန်" : "Cancel Processing"}
  </button>
)}
                  {jobStatus && <div className="inline-notice"><Activity size={16}/>{jobStatus}</div>}
                  {cues.length > 0 && <div className="subtitle-results"><strong>{language === "my" ? `တွေ့ရှိသော စာတန်း ${cues.length} ကြောင်း` : `${cues.length} subtitle cues found`}</strong>{cues.slice(0, 12).map(cue => <div className="cue-row" key={cue.index}><small>{formatTime(cue.start)} – {formatTime(cue.end)}</small><p>{cue.text}</p>{cue.translated_text && <p className="cue-translation">{cue.translated_text}</p>}</div>)}{cues.length > 12 && <small>{language === "my" ? `နောက်ထပ် ${cues.length-12} ကြောင်းရှိသည်။` : `${cues.length-12} more cues are available through the API.`}</small>}</div>}
                  {cues.length > 0 && <section style={{ marginTop: 22, padding: 16, border: "1px solid rgba(130,160,200,.28)", borderRadius: 16, background: "rgba(10,20,38,.55)", color: "#e8eef8" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap", marginBottom: 14 }}>
                      <div><strong style={{ fontSize: 17 }}>{language === "my" ? "စာတန်းပြင်ဆင်ရန်" : "Subtitle Editor"}</strong><div style={{ color: "#9aabc4", fontSize: 12, marginTop: 4 }}>{language === "my" ? `စာတန်း ${cues.length} ကြောင်းလုံးကို ပြင်ဆင်နိုင်သည်` : `Edit all ${cues.length} subtitle cues`}</div></div>
                      <select value={subtitleLanguage} onChange={e => setSubtitleLanguage(e.target.value as "my" | "en")} style={{ padding: "9px 12px", borderRadius: 9, background: "#17243a", color: "white", border: "1px solid #42536d" }}><option value="my">မြန်မာစာတန်း</option><option value="en">English subtitles</option></select>
                    </div>
                    <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(135px,1fr))", gap: 10, marginBottom: 16 }}>
                      <label style={{ fontSize: 12, color: "#aebbd0" }}>Font family<select value={fontFamily} onChange={e=>setFontFamily(e.target.value)} style={editorInput}><option>Myanmar Text</option><option>Padauk</option><option>Arial</option></select></label>
                      <label style={{ fontSize: 12, color: "#aebbd0" }}>Font size<select value={fontSize} onChange={e=>setFontSize(Number(e.target.value))} style={editorInput}><option value={28}>28</option><option value={32}>32</option><option value={36}>36</option><option value={42}>42</option><option value={48}>48</option><option value={54}>54</option></select></label>
                      <label style={{ fontSize: 12, color: "#aebbd0" }}>Text color<input type="color" value={fontColor} onChange={e=>setFontColor(e.target.value)} style={{ ...editorInput, height: 38, padding: 3 }} /></label>
                      <label style={{ fontSize: 12, color: "#aebbd0" }}>Outline color<input type="color" value={outlineColor} onChange={e=>setOutlineColor(e.target.value)} style={{ ...editorInput, height: 38, padding: 3 }} /></label>
                      <label style={{ fontSize: 12, color: "#aebbd0" }}>Background opacity: {backgroundOpacity}%<input type="range" min="0" max="90" value={backgroundOpacity} onChange={e=>setBackgroundOpacity(Number(e.target.value))} style={{ ...editorInput, padding: 0 }} /></label>
                      <label style={{ fontSize: 12, color: "#aebbd0" }}>Position<select value={subtitlePosition} onChange={e=>setSubtitlePosition(e.target.value)} style={editorInput}><option value="bottom">Bottom</option><option value="middle">Middle</option><option value="top">Top</option></select></label>
                    </div>
                    <div style={{ display: "grid", gap: 12 }}>
                      {cues.map((cue, i) => <div key={`${cue.index}-${i}`} style={{ padding: 12, borderRadius: 12, background: "rgba(255,255,255,.045)", border: "1px solid rgba(150,170,200,.16)" }}>
                        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 9 }}><strong style={{ fontSize: 12, color: "#7ddbd2" }}>#{i+1}</strong><button type="button" onClick={()=>setCues(current=>current.filter((_,j)=>j!==i).map((c,j)=>({...c,index:j+1})))} style={{ border: "1px solid #704b59", color: "#ff9cab", background: "transparent", borderRadius: 7, padding: "5px 9px", cursor: "pointer" }}>{language === "my" ? "ဖျက်ရန်" : "Delete"}</button></div>
                        <div style={{ display: "grid", gridTemplateColumns: "repeat(2,minmax(0,1fr))", gap: 8, marginBottom: 8 }}><label style={{ fontSize: 11, color: "#9aabc4" }}>Start (seconds)<input type="number" min="0" step="0.1" value={cue.start} onChange={e=>updateCue(i,"start",Math.max(0,Number(e.target.value)))} style={editorInput}/></label><label style={{ fontSize: 11, color: "#9aabc4" }}>End (seconds)<input type="number" min="0" step="0.1" value={cue.end} onChange={e=>updateCue(i,"end",Math.max(0,Number(e.target.value)))} style={editorInput}/></label></div>
                        <label style={{ display: "block", fontSize: 11, color: "#9aabc4", marginBottom: 7 }}>English<input value={cue.text} onChange={e=>updateCue(i,"text",e.target.value)} style={editorInput}/></label>
                        <label style={{ display: "block", fontSize: 11, color: "#9aabc4" }}>မြန်မာဘာသာပြန်<textarea value={cue.translated_text} onChange={e=>updateCue(i,"translated_text",e.target.value)} rows={2} style={{ ...editorInput, resize: "vertical", lineHeight: 1.6 }}/></label>
                        {cue.end < cue.start && <small style={{ color: "#ff9cab" }}>End time must be after start time.</small>}
                      </div>)}
                    </div>
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 16 }}>
                      <button type="button" onClick={()=>setCues(current=>[...current,{index:current.length+1,start:current.length?current[current.length-1].end:0,end:(current.length?current[current.length-1].end:0)+3,text:"",translated_text:""}])} style={editorButton}>＋ {language === "my" ? "စာတန်းထပ်ထည့်ရန်" : "Add subtitle"}</button>
                      <button type="button" onClick={()=>exportSrt(subtitleLanguage)} style={editorButton}>Download {subtitleLanguage.toUpperCase()} SRT</button>
                      <button type="button" onClick={()=>exportVtt(subtitleLanguage)} style={editorButton}>Download {subtitleLanguage.toUpperCase()} VTT</button>
                      <button type="button" onClick={exportAss} style={{ ...editorButton, background: "linear-gradient(90deg,#38bfc0,#7195f5)", color: "#071526", border: 0 }}>Download Styled ASS</button>
                    </div>
                    <div style={{ marginTop: 16, padding: 14, borderRadius: 12, border: "1px solid rgba(56,191,192,.35)", background: "rgba(26,72,83,.18)" }}>
                      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10, flexWrap: "wrap" }}>
                        <div><strong style={{ color: "#7ddbd2" }}>{language === "my" ? "MP4 Video Export" : "Burn-in MP4 Export"}</strong><div style={{ color: "#9aabc4", fontSize: 11, marginTop: 4 }}>{language === "my" ? "ရွေးထားသောစာတန်းနှင့် Style ကို Video ထဲ အပြီးထည့်မည်။" : "Permanently burn the selected subtitles and styling into your video."}</div></div>
                        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                          <button type="button" onClick={startRender} disabled={rendering || !job} style={{ ...editorButton, background: "linear-gradient(90deg,#38bfc0,#7195f5)", color: "#071526", border: 0, opacity: rendering || !job ? .55 : 1 }}>{rendering ? (language === "my" ? "Render လုပ်နေသည်..." : "Rendering...") : (language === "my" ? "MP4 Export စတင်ရန်" : "Render MP4")}</button>
                          {rendering && <button type="button" onClick={cancelRender} style={{ ...editorButton, borderColor: "#a45b69", color: "#ffb0bd" }}>{language === "my" ? "ရပ်ရန်" : "Cancel"}</button>}
                          {rendered && <button type="button" onClick={downloadRenderedVideo} style={{ ...editorButton, background: "#1e8c72", borderColor: "#1e8c72", color: "white" }}>{language === "my" ? "MP4 ဒေါင်းလုဒ်" : "Download MP4"}</button>}
                        </div>
                      </div>
                      {(rendering || rendered || renderStage) && <div style={{ marginTop: 12 }}><div style={{ display: "flex", justifyContent: "space-between", fontSize: 11, color: "#aebbd0", marginBottom: 6 }}><span>{renderStage}</span><strong>{renderProgress}%</strong></div><div style={{ height: 8, borderRadius: 99, overflow: "hidden", background: "#26364d" }}><div style={{ width: `${renderProgress}%`, height: "100%", background: "linear-gradient(90deg,#38bfc0,#7195f5)", transition: "width .35s" }}/></div></div>}
                    </div>
                    <div style={{ marginTop: 12, fontSize: 11, color: "#9aabc4", lineHeight: 1.6 }}>{language === "my" ? "SRT/VTT တွင် စာသားနှင့် Timing သာပါဝင်သည်။ MP4 Export တွင် ရွေးချယ်ထားသော မြန်မာစာတန်းကို Video ထဲ အပြီး Burn-in လုပ်ပေးမည်။" : "SRT/VTT contain text and timing only. MP4 export permanently burns the selected Burmese or English subtitles into the video."}</div>
                  </section>}
                </div>
              )}
              {error && <div className="error-message"><X size={16}/>{error}</div>}
              <div className="privacy-strip" id="privacy"><div className="privacy-icon"><ShieldCheck size={19}/></div><div><strong>{t.privacy}</strong><p>{t.privacySub}</p></div><span className="privacy-status"><span/> PRIVATE</span></div>
            </div>

            <aside className="workflow-panel" id="workflow">
              <div className="workflow-title"><span className="workflow-icon"><Activity size={17}/></span><div><strong>{t.workflow}</strong><small>YOUR SUBTITLE JOURNEY</small></div></div>
              <div className="workflow-list">
                {[t.stage1,t.stage2,t.stage3,t.stage4].map((stage,i) => (
                  <div className={`workflow-item ${i===0 ? "current" : ""}`} key={stage}>
                    <div className="workflow-number">{i===0 ? <Check size={15}/> : `0${i+1}`}</div>
                    <div><strong>{stage}</strong><small>{["Select a source video","Extract, detect or transcribe","Context-aware Myanmar translation","Review subtitles and render"][i]}</small></div>
                    {i===0 && <span className="current-label">CURRENT</span>}
                  </div>
                ))}
              </div>
              <div className="workflow-foot"><div className="mini-shield"><ShieldCheck size={16}/></div><p><strong>Audio stays original.</strong><br/>Only the subtitle layer is localized.</p></div>
            </aside>
          </div>
        </section>

        <section className="notice-section">
          <div className="notice-icon"><Activity size={19}/></div>
          <div><strong>{t.noteTitle}</strong><p>{t.note}</p></div>
          <span className="phase-pill">PHASE 5</span>
        </section>
      </main>

      <footer><div className="footer-brand"><span className="brand-mark small"><Clapperboard size={16}/></span><strong>MYANMAR MOVIE SUBTITLE STUDIO</strong></div><p>{t.footer}</p><span>V1.0 · BUILDING IN PHASES</span></footer>
    </div>
  );
}