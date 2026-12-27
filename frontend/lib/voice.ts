// Browser speech (Web Speech API): Chrome and Edge, no key. Chrome sends the audio to Google to transcribe it.
interface RecognitionEvent { results: ArrayLike<ArrayLike<{ transcript: string }>> }
interface Recognition {
  lang: string; interimResults: boolean; continuous: boolean;
  onresult: ((e: RecognitionEvent) => void) | null;
  onerror: ((e: { error: string }) => void) | null;
  onend: (() => void) | null;
  start(): void; abort(): void;
}
type RecognitionCtor = new () => Recognition;

export type VoiceLang = "en-IN" | "hi-IN";

const ctor = () => {
  const w = window as unknown as { SpeechRecognition?: RecognitionCtor; webkitSpeechRecognition?: RecognitionCtor };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition;
};
export const voiceSupported = () => typeof window !== "undefined" && !!ctor() && "speechSynthesis" in window;

export const VOICE_ERRORS: Record<string, string> = {
  "not-allowed": "Microphone access is blocked. Allow it in your browser's site settings, then tap to try again.",
  "service-not-allowed": "This browser doesn't allow speech recognition. Try Chrome or Edge.",
  "audio-capture": "No microphone was found.",
  network: "Speech recognition couldn't connect. Try Chrome or Edge, and check your internet.",
};

/** Listen for one sentence. Returns a function that cancels it (onEnd is then not called). */
export function listen(lang: VoiceLang, onText: (t: string) => void, onEnd: (text: string, error: string | null) => void): () => void {
  const Ctor = ctor();
  if (!Ctor) { onEnd("", "service-not-allowed"); return () => {}; }
  const r = new Ctor();
  let text = "";
  let error: string | null = null;
  let cancelled = false;
  r.lang = lang;
  r.interimResults = true;
  r.continuous = false;
  r.onresult = (e) => {
    if (cancelled) return;
    text = Array.from(e.results).map((x) => x[0].transcript).join(" ").replace(/\s+/g, " ").trim();
    onText(text);
  };
  r.onerror = (e) => { error = e.error; };
  r.onend = () => { if (!cancelled) onEnd(text, error); };
  try { r.start(); } catch { onEnd("", "audio-capture"); }
  return () => { cancelled = true; r.abort(); };
}

// ---- which language is the user speaking? ----------------------------------------------------------
// The browser must be told a language before it listens, so we look at what came back and switch for the
// next sentence. The Indian English recogniser writes Hindi in Roman letters.
const ROMAN_HINDI = /\b(mujhe|mujhko|chahiye|chaiye|chahie|kuch|kuchh|haan|nahi|nahin|karo|kardo|khana|khaana|khilao|accha|acha|achha|bhai|teekha|tikha|andar|mangwa|mangwao|manga|dikhao|batao|namaste|bhook|bhukh|lagi|mera|meri|kya|kaise|yaar|wala|bolo|theek|aur)\b/i;
const ENGLISH_IN_DEVANAGARI = /(?<![\u0900-\u097F])(आई|वांट|वॉन्ट|व्हाट|इज|माय|यू|कैन|गिव|शो|मी|हैव|लाइक|वुड)(?![\u0900-\u097F])/g;

export function detectLang(text: string, current: VoiceLang): VoiceLang {
  const hindi = (text.match(/[\u0900-\u097F]/g) ?? []).length;
  const latin = (text.match(/[a-z]/gi) ?? []).length;
  if (hindi) {
    if ((text.match(ENGLISH_IN_DEVANAGARI) ?? []).length >= 2) return "en-IN";
    return latin > hindi * 3 ? "en-IN" : "hi-IN";
  }
  if (ROMAN_HINDI.test(text)) return "hi-IN";
  // A lone word like "yes" or a dish name says nothing about the language.
  return text.trim().split(/\s+/).length >= 3 ? "en-IN" : current;
}

// ---- speaking -----------------------------------------------------------------------------------
/** What gets read aloud: no Markdown, emoji or symbols a voice would spell out. */
export function speakable(text: string): string {
  const rupees = /[\u0900-\u097F]/.test(text) ? "रुपये" : "rupees";
  return text
    .replace(/[*_#`]/g, "")
    .trim()
    .replace(/(?:₹|\bRs\.?)\s*(\d[\d,]*(?<!,))/g, `$1 ${rupees}`)
    .replace(/~\s*(?=\d)/g, "about ")
    .replace(/(\d)\s*[x×](?=\s|$)/g, "$1,")
    .replace(/\p{Extended_Pictographic}/gu, "")
    .replace(/^\s*[-•]\s+/gm, "")
    .replace(/\s*\n+\s*/g, ". ")
    .replace(/([.!?:,।])\.\s/g, "$1 ")
    .trim();
}

const isSmooth = (v: SpeechSynthesisVoice) => /natural|online|google/i.test(v.name);
const FEMALE = /neerja|swara|aria|jenny|sonia|libby|female|heera|kalpana|zira|susan|hazel/i;
const chosen: Partial<Record<VoiceLang, SpeechSynthesisVoice>> = {}; // one voice per language for the whole visit

/** Smooth voices first, whatever their accent: Windows' built-in Indian voices sound robotic. */
function pickVoice(lang: VoiceLang) {
  if (chosen[lang]) return chosen[lang];
  const score = (v: SpeechSynthesisVoice) => {
    const l = v.lang.replace("_", "-");
    if (l.slice(0, 2) !== lang.slice(0, 2)) return -1;
    return (/natural|online/i.test(v.name) ? 20 : 0) + (/google/i.test(v.name) ? 10 : 0) + (l === lang ? 4 : 0) + (FEMALE.test(v.name) ? 2 : 0);
  };
  const best = window.speechSynthesis.getVoices().map((v) => [score(v), v] as const).filter(([n]) => n >= 0).sort((a, b) => b[0] - a[0])[0]?.[1];
  if (best && isSmooth(best)) chosen[lang] = best;
  return best;
}

let waited = false;
/** Browsers load the smooth online voices a moment after the page: wait for them once, 1.5 s at most. */
function whenVoicesReady(run: () => void): () => void {
  const synth = window.speechSynthesis;
  if (waited || synth.getVoices().some(isSmooth)) { run(); return () => {}; }
  const stop = () => { clearInterval(check); clearTimeout(limit); };
  const go = () => { stop(); waited = true; run(); };
  const check = setInterval(() => { if (synth.getVoices().some(isSmooth)) go(); }, 100);
  const limit = setTimeout(go, 1500);
  return stop;
}

export function stopSpeaking() {
  if (typeof window !== "undefined" && "speechSynthesis" in window) window.speechSynthesis.cancel();
}

/** Speak, then call onDone. Returns a function that cancels both. `onWord` ticks along with the voice. */
export function speak(text: string, onDone: () => void, onWord?: () => void): () => void {
  const synth = window.speechSynthesis;
  synth.cancel();
  // Sentence by sentence: Chrome cuts off single long utterances.
  const parts = (speakable(text).match(/[^.!?।]+[.!?।]*(?:\d+[^.!?।]*[.!?।]*)*/g) ?? []).map((p) => p.trim()).filter(Boolean);
  let timer: ReturnType<typeof setInterval> | undefined;
  const stopWaiting = whenVoicesReady(() => {
    for (const p of parts) {
      const u = new SpeechSynthesisUtterance(p);
      const lang: VoiceLang = /[\u0900-\u097F]/.test(p) ? "hi-IN" : "en-IN";
      u.lang = lang;
      const voice = pickVoice(lang);
      if (voice) u.voice = voice;
      u.rate = 1;
      u.onboundary = () => onWord?.();
      synth.speak(u);
    }
    // Polling, because browsers sometimes never fire "end".
    let quiet = 0;
    timer = setInterval(() => {
      quiet = synth.speaking || synth.pending ? 0 : quiet + 1;
      if (quiet >= 2) { clearInterval(timer); onDone(); }
    }, 200);
  });
  return () => { stopWaiting(); clearInterval(timer); synth.cancel(); };
}
